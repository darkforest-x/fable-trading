import AppKit
import Foundation
import SwiftUI


@MainActor @Observable
final class ChartTabState: Identifiable {
    let id: UUID
    var symbol: String {
        didSet { if symbol != oldValue { onPersistableChange?() } }
    }
    var period: CandlePeriod {
        didSet { if period != oldValue { onPersistableChange?() } }
    }
    var overlayConfig: ChartOverlayConfig {
        didSet { if overlayConfig != oldValue { onPersistableChange?() } }
    }
    /// Fired when symbol / period / overlay toggles change so the workspace can persist them across restarts.
    @ObservationIgnored var onPersistableChange: (() -> Void)?

    let repo = CandleRepository()
    let controller = ChartCanvasController()

    var mondayLevels: MondayLevelsPayload?
    var historicalMondays: [MondayLevelsPayload] = []
    var monthRanges: [MonthFirstWeekRange] = []
    /// Live active 4H trendline fetched from `/api/trendline-line`.
    var backendTrendline: TrendlineSegment?
    /// Last `/api/trendline-line` status (`ready` / `unavailable`) & reason (`stale_scan`, etc.).
    var trendlineStatus: String?
    var trendlineReason: String?
    /// Event-locked 4H trendline from a clicked break/touch row (never overwritten by async `/api/trendline-line`).
    var eventTrendline: TrendlineSegment?
    /// True when viewing a clicked trendline break/touch event so noisy historical weekly lines stay muted.
    var isTrendlineFocusMode: Bool = false
    var eventMarkers: [ChartEventMarker] = []
    var drawings: [ChartDrawingItem] = []

    var activeTrendline: TrendlineSegment? { eventTrendline ?? backendTrendline }

    /// Non-nil when inspecting a historical strategy backtest trade on Binance/OKX candles.
    var replayPayload: StrategyBacktestCandlesPayload?
    var replayLoading = false
    var replayError: String?

    /// TradingView-grade Bar Replay engine (works seamlessly across timeframes on both live & strategy charts).
    var barReplayActive: Bool = false
    var barReplayPicking: Bool = false
    var barReplayIndex: Int = 0
    /// Single source of truth for replay clock (close timestamp of the latest visible replay bar in UTC seconds).
    var barReplayCursorTime: Double? = nil
    /// Dedicated historical candle buffer when replaying an earlier date or switching to finer timeframes.
    var barReplaySourceCandles: [Candle]? = nil
    var barReplayLoading: Bool = false
    /// Non-nil when switching symbols during Bar Replay lands before that symbol's listing / available history.
    var barReplayNoDataMessage: String? = nil
    var barReplayPlaying: Bool = false
    var barReplaySpeed: Double = 3.0

    var indicators: ComputedIndicators = .empty
    var cloudV19: SpikeCloudV19Snapshot = .empty
    var playbookModelsV1: PlaybookModelSnapshot = .empty
    var playbookModels: PlaybookModelSnapshot = .empty
    var playbookModelsV3: PlaybookModelV3Snapshot = .empty
    var orderSignalV3: OrderSignalV3Snapshot = .empty
    var momentumV1: MomentumV1Snapshot = .empty
    var spikeBurstV1: SpikeBurstV1Snapshot = .empty
    var spikeBurstV9: SpikeBurstV9Snapshot = .empty
    var spikeBurstV131: SpikeBurstV131Snapshot = .empty
    var fanshenV1: FanshenV1Snapshot = .empty
    var stochastic: StochasticSnapshot = .empty
    var bybitFunding: BybitFundingSnapshot = .empty
    /// Cached merged month-first-week ranges so 120Hz canvas frames never re-scan thousands of bars with Calendar.
    var cachedMergedMonthRanges: [MonthFirstWeekRange] = []
    var indicatorSettings: IndicatorSettings = .default
    /// Full native 4H history (multi-year progressive fetch) for 1:1 V1.9 4H Main Trendline V1.3 across ALL history.
    var h4TrendCandles: [Candle] = []
    private var h4ReachedOldest = false
    private var h4ExtendingOlder = false
    /// On-demand auxiliary 5m & 1H bars for native `做单指标 V3.0` (only fetched when `showOrderSignalV3` is enabled).
    var auxM5Candles: [Candle] = []
    var auxH1Candles: [Candle] = []
    private var auxOrderSignalSymbol = ""
    private var auxOrderSignalTask: Task<Void, Never>?
    /// On-demand auxiliary 1H / 15m bars for `SPIKE 云带 V1.9` when user switches plan timeframe away from default 12H.
    var auxCloudH1Candles: [Candle] = []
    var auxCloudM15Candles: [Candle] = []
    private var auxCloudH1Symbol = ""
    private var auxCloudM15Symbol = ""
    private var auxCloudTask: Task<Void, Never>?
    /// On-demand auxiliary 1D/15m/5m/1H bars for `SPIKE V13.1` (HTF trendline & 15m->1H SMA60 / 5m->15m EMA120 / V12.8 1H roll).
    var auxD1Candles: [Candle] = []
    private var auxV131FetchedKeys: Set<String> = []
    private var auxV131Task: Task<Void, Never>?
    /// On-demand auxiliary 1H bars for `SPIKE 模型标注 V1.0 / V2.0` when viewing non-1H timeframes (e.g. 15m / 30m / 4H / 12H).
    private var auxPlaybookH1Symbol = ""
    private var auxPlaybookH1Task: Task<Void, Never>?
    /// On-demand auxiliary 15m bars for `SPIKE 模型标注 V3.0` to pin exact 15m >=30% deep-retest body rejection markers on 1H/30m charts.
    private var auxPlaybookV3M15Symbol = ""
    private var auxPlaybookV3M15Task: Task<Void, Never>?
    /// Shared BTC-USDT-SWAP 1H benchmark injected by WorkspaceStore for M4-A SMT divergence & M4-B leader rotation.
    var btcBenchmarkH1: [Candle] = []
    var cachedCloudSignals: [CloudSignalItem] = []
    var pineResults: [PineEvaluationResult] = []
    private var contextSymbol = ""
    private var contextTask: Task<Void, Never>?
    private var h4HistoryTask: Task<Void, Never>?
    private var replayTask: Task<Void, Never>?
    private var barReplayTask: Task<Void, Never>?
    private var barReplayFetchTask: Task<Void, Never>?
    private var barReplayForwardLoading = false
    var barReplayBackwardLoading = false
    private var barReplayReachedGenesis = false
    /// Cached exact exchange genesis timestamp (ms) per `"SYMBOL|PERIOD"` so Earliest Date & Calendar disable work in 0ms.
    var earliestAvailableMsByKey: [String: Double] = [:]

    var currentEarliestAvailableMs: Double? {
        earliestAvailableMsByKey["\(symbol.uppercased())|\(effectivePeriod.rawValue)"]
            ?? earliestAvailableMsByKey["\(symbol.uppercased())|ANY"]
    }

    var sourceCandles: [Candle] {
        replayPayload?.candles ?? barReplaySourceCandles ?? repo.candles
    }

    var effectivePeriod: CandlePeriod {
        if let rp = replayPayload, let p = CandlePeriod(rawValue: rp.bar) {
            return p
        }
        return period
    }

    /// Strict causal slice when Bar Replay is trimmed; full candle series otherwise.
    var visibleCandles: [Candle] {
        let src = sourceCandles
        guard barReplayActive, !barReplayPicking else { return src }
        if barReplayNoDataMessage != nil { return [] }
        if barReplayLoading && barReplaySourceCandles == nil && repo.activeSymbol != symbol { return [] }
        guard !src.isEmpty else { return src }
        let idx: Int
        if let cursor = barReplayCursorTime {
            // If even the earliest available bar closes strictly after the replay cursor, the symbol had no data yet.
            if src[0].time + effectivePeriod.seconds > cursor + 1.0 {
                return []
            }
            // Anchor slice strictly to `barReplayCursorTime` so async prepended older bars NEVER shift the cut point!
            idx = Self.indexAtOrBefore(cursorCloseTime: cursor, in: src, periodSeconds: effectivePeriod.seconds)
        } else {
            idx = max(0, min(barReplayIndex, src.count - 1))
        }
        if idx >= src.count - 1 { return src }
        return Array(src.prefix(idx + 1))
    }

    /// Exact causal cutoff timestamp (UTC epoch seconds) of the current replay bar's close.
    /// Nil when live or while hovering the scissor cut preview.
    var barReplayCutoffTime: Double? {
        guard barReplayActive, !barReplayPicking, let last = visibleCandles.last else { return nil }
        return last.time + effectivePeriod.seconds
    }

    /// Strictly causal 4H trendline: never leaks a future trendline whose right anchor B wasn't formed yet at replay time.
    var effectiveTrendline: TrendlineSegment? {
        let raw: TrendlineSegment? = replayPayload?.trendline?.asTrendlineSegment ?? activeTrendline
        guard let seg = raw else { return nil }
        if let cutoff = barReplayCutoffTime {
            let cutoffMs = cutoff * 1000.0
            let formedMs = max(seg.bMs, seg.knownMs ?? seg.bMs)
            if formedMs > cutoffMs {
                return nil
            }
        }
        return seg
    }

    var effectiveMonthRanges: [MonthFirstWeekRange] {
        guard let cutoff = barReplayCutoffTime else { return monthRanges }
        let cutoffMs = cutoff * 1000.0
        return monthRanges.filter { $0.startMs <= cutoffMs }
    }

    var effectiveHistoricalMondays: [MondayLevelsPayload] {
        let base: [MondayLevelsPayload]
        if let rp = replayPayload, let wr = rp.weeklyRanges, !wr.isEmpty {
            base = wr
        } else {
            base = historicalMondays
        }
        guard let cutoff = barReplayCutoffTime else { return base }
        let cutoffMs = cutoff * 1000.0
        return base.filter { $0.endMs <= cutoffMs }
    }

    var effectiveMondayLevels: MondayLevelsPayload? {
        if let cutoff = barReplayCutoffTime {
            let cutoffMs = cutoff * 1000.0
            var candidates = effectiveHistoricalMondays
            if replayPayload == nil, let live = mondayLevels, live.isReady, live.endMs <= cutoffMs {
                if !candidates.contains(where: { $0.week == live.week }) {
                    candidates.append(live)
                }
            }
            return candidates.sorted(by: { $0.startMs < $1.startMs }).last
        }
        if let rp = replayPayload {
            return rp.weeklyRanges?.last
        }
        return mondayLevels
    }

    init(id: UUID = UUID(), symbol: String = "ETH-USDT-SWAP", period: CandlePeriod = .h1, overlayConfig: ChartOverlayConfig = ChartOverlayConfig()) {
        self.id = id
        self.symbol = symbol
        self.period = period
        self.overlayConfig = overlayConfig
        self.drawings = DrawingStore.shared.items(for: symbol)
    }

    func activate() {
        if !(barReplayActive && !barReplayPicking && barReplaySourceCandles != nil) {
            repo.switchTo(symbol: symbol, period: period)
        }
        if contextSymbol != symbol {
            loadSymbolContext(force: true)
        }
        recomputeIndicators()
    }

    func setSymbol(
        _ next: String,
        period nextPeriod: CandlePeriod? = nil,
        focusTime: Double? = nil,
        pineScripts: [PineUserScript] = []
    ) {
        let normalized = next.isEmpty ? "ETH-USDT-SWAP" : next
        let p = nextPeriod ?? period
        let symbolChanged = (normalized != symbol)
        let periodChanged = (p != period)
        let preserveFreeReplay = (replayPayload == nil && barReplayActive)
        let preservedPicking = preserveFreeReplay ? barReplayPicking : false
        let preservedCursor: Double? = (preserveFreeReplay && !barReplayPicking)
            ? (barReplayCursorTime ?? visibleCandles.last.map { $0.time + period.seconds })
            : nil

        let hadNoData = (barReplayNoDataMessage != nil)
        stopBarReplayPlayback()
        barReplayFetchTask?.cancel()
        barReplayNoDataMessage = nil
        replayPayload = nil
        replayError = nil

        if !preserveFreeReplay {
            barReplayActive = false
            barReplayPicking = false
            barReplayCursorTime = nil
            barReplaySourceCandles = nil
            barReplayLoading = false
        } else if !symbolChanged && !periodChanged {
            // Re-selecting the same symbol/period while already replaying: keep current slice untouched unless retrying no-data.
            if preservedPicking || (!hadNoData && !(barReplaySourceCandles ?? []).isEmpty) {
                return
            }
            if !preservedPicking {
                barReplaySourceCandles = []
                barReplayIndex = 0
                barReplayLoading = true
            }
        } else if !preservedPicking {
            // Prevent any flash of live candles before the new symbol's historical slice loads.
            barReplaySourceCandles = []
            barReplayIndex = 0
            barReplayLoading = true
        } else {
            barReplaySourceCandles = nil
            barReplayLoading = false
        }

        symbol = normalized
        period = p
        if symbolChanged {
            drawings = DrawingStore.shared.items(for: normalized)
            controller.selectedDrawingId = nil
            controller.draftDrawing = nil
            controller.quickMeasure = nil
            backendTrendline = nil
            trendlineStatus = nil
            trendlineReason = nil
            eventTrendline = nil
            isTrendlineFocusMode = false
            mondayLevels = nil
            historicalMondays = []
            monthRanges = []
            h4TrendCandles = []
            h4ReachedOldest = false
            h4ExtendingOlder = false
            auxM5Candles = []
            auxH1Candles = []
            auxOrderSignalSymbol = ""
            auxOrderSignalTask?.cancel()
            auxOrderSignalTask = nil
            auxCloudH1Candles = []
            auxCloudM15Candles = []
            auxCloudH1Symbol = ""
            auxCloudM15Symbol = ""
            auxCloudTask?.cancel()
            auxCloudTask = nil
            auxD1Candles = []
            auxV131FetchedKeys = []
            auxV131Task?.cancel()
            auxV131Task = nil
            auxPlaybookH1Symbol = ""
            auxPlaybookH1Task?.cancel()
            auxPlaybookH1Task = nil
            auxPlaybookV3M15Symbol = ""
            auxPlaybookV3M15Task?.cancel()
            auxPlaybookV3M15Task = nil
            playbookModelsV1 = .empty
            playbookModels = .empty
            playbookModelsV3 = .empty
            momentumV1 = .empty
            spikeBurstV1 = .empty
            spikeBurstV9 = .empty
            spikeBurstV131 = .empty
            fanshenV1 = .empty
            stochastic = .empty
            eventMarkers = []
        } else {
            eventTrendline = nil
            isTrendlineFocusMode = false
        }

        if preserveFreeReplay {
            if preservedPicking {
                repo.switchTo(symbol: normalized, period: p)
                if symbolChanged {
                    loadSymbolContext(force: true)
                }
                controller.markNeedsResetToLatest()
                recomputeIndicators()
                if !pineScripts.isEmpty {
                    recomputePineScripts(pineScripts)
                }
            } else if let cursor = preservedCursor {
                barReplayActive = true
                barReplayPicking = false
                barReplayCursorTime = cursor
                if symbolChanged {
                    loadSymbolContext(force: true)
                }
                recomputeIndicators()
                loadFreeReplayWindow(
                    aroundCursorTime: cursor,
                    targetPeriod: p,
                    pineScripts: pineScripts,
                    preserveExactCursor: true
                )
            }
            return
        }

        repo.switchTo(symbol: normalized, period: p)
        if symbolChanged {
            loadSymbolContext(force: true)
        }
        if let focusTime {
            repo.ensureCovers(timeSeconds: focusTime)
            controller.setFocus(time: focusTime)
        } else {
            controller.markNeedsResetToLatest()
        }
        recomputeIndicators()
    }

    /// TradingView-grade timeframe switch:
    /// - During Bar Replay, NEVER exits replay; seamlessly syncs the new timeframe to the exact `barReplayCursorTime`.
    /// - Automatically fetches OKX historical candles around `barReplayCursorTime` when drilling into finer periods (e.g. 12H -> 15m/5m).
    func setPeriod(_ nextPeriod: CandlePeriod, pineScripts: [PineUserScript] = []) {
        if let replay = replayPayload {
            let preserveCursor = (barReplayActive && !barReplayPicking && barReplayIndex < replay.candles.count - 1) ? barReplayCursorTime : nil
            loadReplay(track: replay.track, tradeId: replay.tradeId, period: nextPeriod, pineScripts: pineScripts, preserveCursorTime: preserveCursor)
            return
        }
        guard nextPeriod != period else { return }

        if barReplayActive {
            stopBarReplayPlayback()
            barReplayFetchTask?.cancel()
            period = nextPeriod

            if barReplayPicking {
                barReplaySourceCandles = nil
                controller.markNeedsResetToLatest()
                repo.switchTo(symbol: symbol, period: nextPeriod)
                recomputeIndicators()
                recomputePineScripts(pineScripts)
                return
            }

            let targetCursor = barReplayCursorTime ?? visibleCandles.last.map { $0.time + period.seconds }
            if let cursor = targetCursor {
                barReplayCursorTime = cursor
                loadFreeReplayWindow(aroundCursorTime: cursor, targetPeriod: nextPeriod, pineScripts: pineScripts)
                return
            }
        }

        stopBarReplayPlayback()
        barReplayFetchTask?.cancel()
        barReplayActive = false
        barReplayPicking = false
        barReplayCursorTime = nil
        barReplaySourceCandles = nil
        barReplayLoading = false
        period = nextPeriod
        controller.markNeedsResetToLatest()
        repo.switchTo(symbol: symbol, period: nextPeriod)
        recomputeIndicators()
        recomputePineScripts(pineScripts)
    }

    func loadReplay(
        track: String,
        tradeId: Int,
        period replayPeriod: CandlePeriod,
        pineScripts: [PineUserScript] = [],
        preserveCursorTime: Double? = nil
    ) {
        replayTask?.cancel()
        stopBarReplayPlayback()
        replayLoading = true
        replayError = nil

        let isPaperTrade = tradeId >= BacktestTradeRow.paperIdBase
        let needsFineOkxDrill =
            !isPaperTrade && (
                (track.hasPrefix("live-tl4h-") && (replayPeriod == .m5 || replayPeriod == .m15 || replayPeriod == .m30)) ||
                (track == "live-cloud-v17" && (replayPeriod == .h1 || replayPeriod == .h4))
            )
        let backendPeriod: CandlePeriod = {
            if replayPeriod.isDerived { return replayPeriod.fetchSource }
            if isPaperTrade { return replayPeriod }
            if track == "live-cloud-v17" { return .h12 }
            if track.hasPrefix("live-tl4h-") && needsFineOkxDrill { return .h1 }
            return replayPeriod
        }()

        replayTask = Task { [weak self] in
            guard let self else { return }
            defer { self.replayLoading = false }
            do {
                let base: StrategyBacktestCandlesPayload = try await MonitorAPI.shared.get(
                    "/api/strategy-backtest/candles",
                    query: [
                        URLQueryItem(name: "track", value: track),
                        URLQueryItem(name: "trade", value: String(tradeId)),
                        URLQueryItem(name: "period", value: backendPeriod.rawValue),
                    ],
                    timeout: 15
                )
                guard !Task.isCancelled else { return }

                var resolved = base
                if replayPeriod.isDerived {
                    resolved = base.replacingCandles(CandleAggregator.aggregate(base.candles, into: replayPeriod), bar: replayPeriod.rawValue)
                }
                if needsFineOkxDrill {
                    let stepMs = Int64(replayPeriod.seconds * 1000)
                    let tEntry = Int64(base.backtestTrade.entryStartMs ?? base.backtestTrade.entryMs)
                    let tExit = Int64(max(base.backtestTrade.exitMs, Double(tEntry)))
                    let startMs = tEntry - stepMs * 160
                    let endMs = tExit + stepMs * 50
                    let fine = await MonitorAPI.shared.fetchOkxHistoricalCandles(
                        instId: base.backtestTrade.swapSymbol,
                        period: replayPeriod,
                        startMs: startMs,
                        endMs: endMs
                    )
                    guard !Task.isCancelled else { return }
                    if fine.count >= 20 {
                        resolved = base.replacingCandles(fine, bar: replayPeriod.rawValue, source: "OKX")
                    }
                }

                self.replayPayload = resolved
                self.barReplaySourceCandles = nil
                self.barReplayActive = true
                self.barReplayPicking = false
                if let cursor = preserveCursorTime {
                    let idx = Self.indexAtOrBefore(cursorCloseTime: cursor, in: resolved.candles, periodSeconds: replayPeriod.seconds)
                    self.barReplayIndex = idx
                    if idx < resolved.candles.count {
                        self.barReplayCursorTime = resolved.candles[idx].time + replayPeriod.seconds
                    }
                } else {
                    self.barReplayIndex = max(0, resolved.candles.count - 1)
                    self.barReplayCursorTime = resolved.candles.last.map { $0.time + replayPeriod.seconds }
                }
                self.recomputeIndicators()
                if !pineScripts.isEmpty {
                    self.recomputePineScripts(pineScripts)
                }
            } catch is CancellationError {
                return
            } catch {
                guard !Task.isCancelled else { return }
                self.replayError = error.localizedDescription
            }
        }
    }

    func exitReplay() {
        replayTask?.cancel()
        barReplayFetchTask?.cancel()
        stopBarReplayPlayback()
        barReplayActive = false
        barReplayPicking = false
        barReplayCursorTime = nil
        barReplaySourceCandles = nil
        barReplayLoading = false
        barReplayNoDataMessage = nil
        replayPayload = nil
        replayError = nil
        controller.hasInitializedFit = false
        activate()
    }

    // MARK: - 1:1 TradingView Multi-Timeframe Causal Bar Replay Engine

    static func indexAtOrBefore(cursorCloseTime: Double, in bars: [Candle], periodSeconds: Double) -> Int {
        guard !bars.isEmpty else { return 0 }
        // Find the last candle whose close time (bar.time + periodSeconds) <= cursorCloseTime + tiny tolerance.
        let tol = 1.0
        var lo = 0
        var hi = bars.count - 1
        var best = 0
        while lo <= hi {
            let mid = (lo + hi) >> 1
            if bars[mid].time + periodSeconds <= cursorCloseTime + tol {
                best = mid
                lo = mid + 1
            } else {
                hi = mid - 1
            }
        }
        return best
    }

    func toggleFreeBarReplay(pineScripts: [PineUserScript]) {
        if barReplayActive && replayPayload == nil {
            exitBarReplay(pineScripts: pineScripts)
        } else {
            barReplayActive = true
            beginBarReplayPick(pineScripts: pineScripts)
        }
    }

    func beginBarReplayPick(pineScripts: [PineUserScript]) {
        stopBarReplayPlayback()
        barReplayActive = true
        barReplayPicking = true
        barReplayNoDataMessage = nil
        if replayPayload == nil && (barReplaySourceCandles?.isEmpty == true || repo.activeSymbol != symbol || repo.activePeriod != period) {
            barReplaySourceCandles = nil
            repo.switchTo(symbol: symbol, period: period)
        }
        recomputeIndicators()
        recomputePineScripts(pineScripts)
    }

    func commitBarReplayCut(at index: Int, pineScripts: [PineUserScript]) {
        let src = sourceCandles
        guard !src.isEmpty else { return }
        stopBarReplayPlayback()
        let clamped = max(0, min(index, src.count - 1))
        barReplayActive = true
        barReplayPicking = false
        barReplayNoDataMessage = nil
        barReplayIndex = clamped
        let closeTime = src[clamped].time + effectivePeriod.seconds
        barReplayCursorTime = closeTime
        recomputeIndicators()
        recomputePineScripts(pineScripts)
        controller.jumpToLatestKeepingSpacing()
        controller.hasInitializedFit = true
        ensureHistoricalMondaysCover(aroundSec: closeTime)
    }

    /// Pure helper for prepending older candles while keeping the exact replay cut candle invariant.
    static func prependCandlesPreservingCut(
        existing: [Candle],
        older: [Candle],
        cursorCloseTime: Double?,
        fallbackIndex: Int,
        periodSeconds: Double
    ) -> (merged: [Candle], updatedIndex: Int) {
        var byTime: [Double: Candle] = [:]
        for c in older where c.isValid { byTime[c.time] = c }
        for c in existing where c.isValid { byTime[c.time] = c }
        let merged = byTime.values.sorted { $0.time < $1.time }
        guard !merged.isEmpty else { return ([], 0) }
        if let cursor = cursorCloseTime {
            let idx = indexAtOrBefore(cursorCloseTime: cursor, in: merged, periodSeconds: periodSeconds)
            return (merged, idx)
        }
        let delta = max(0, merged.count - existing.count)
        return (merged, min(merged.count - 1, max(0, fallbackIndex + delta)))
    }

    func resolveEarliestAvailableMs(period targetPeriod: CandlePeriod? = nil) async -> Double? {
        let sym = symbol.uppercased()
        let p = targetPeriod ?? effectivePeriod
        let cacheKey = "\(sym)|\(p.rawValue)"
        if let cached = earliestAvailableMsByKey[cacheKey], cached > 0 {
            return cached
        }
        if let res: FullHistoryEarliestPayload = try? await MonitorAPI.shared.get(
            "/api/full-history/earliest",
            query: [
                URLQueryItem(name: "symbol", value: sym),
                URLQueryItem(name: "period", value: p.fetchSource.rawValue),
            ],
            timeout: 8
        ), res.earliestMs > 0 {
            earliestAvailableMsByKey[cacheKey] = res.earliestMs
            return res.earliestMs
        }
        if let direct = await MonitorAPI.shared.probeOkxEarliestCandleMs(instId: sym, period: p), direct > 0 {
            earliestAvailableMsByKey[cacheKey] = direct
            return direct
        }
        return sourceCandles.first.map { $0.time * 1000.0 }
    }

    func prefetchEarliestAvailableDate() {
        let p = effectivePeriod
        Task { [weak self] in
            _ = await self?.resolveEarliestAvailableMs(period: p)
        }
    }

    func pickEarliestReplayBar(pineScripts: [PineUserScript]) {
        if replayPayload != nil {
            let src = sourceCandles
            guard !src.isEmpty else { return }
            commitBarReplayCut(at: min(20, max(0, src.count - 1)), pineScripts: pineScripts)
            return
        }
        let p = period
        barReplayActive = true
        barReplayPicking = false
        barReplayLoading = true
        barReplayFetchTask?.cancel()
        barReplayFetchTask = Task { [weak self] in
            guard let self else { return }
            guard let earliestMs = await self.resolveEarliestAvailableMs(period: p) else {
                self.barReplayLoading = false
                let src = self.sourceCandles
                if !src.isEmpty {
                    self.commitBarReplayCut(at: min(20, max(0, src.count - 1)), pineScripts: pineScripts)
                }
                return
            }
            guard !Task.isCancelled, self.barReplayActive else { return }
            let startCursorSec = earliestMs / 1000.0 + p.seconds * 24.0
            self.barReplayCursorTime = startCursorSec
            self.loadFreeReplayWindow(aroundCursorTime: startCursorSec, targetPeriod: p, pineScripts: pineScripts)
        }
    }

    func pickRandomReplayBar(pineScripts: [PineUserScript]) {
        if replayPayload != nil {
            let total = sourceCandles.count
            guard total > 10 else { return }
            let lo = max(15, Int(Double(total) * 0.2))
            let hi = max(lo, Int(Double(total) * 0.8))
            commitBarReplayCut(at: Int.random(in: lo...hi), pineScripts: pineScripts)
            return
        }
        let p = period
        barReplayActive = true
        barReplayPicking = false
        barReplayLoading = true
        barReplayFetchTask?.cancel()
        barReplayFetchTask = Task { [weak self] in
            guard let self else { return }
            let nowSec = Date().timeIntervalSince1970
            let earliestSec: Double
            if let ms = await self.resolveEarliestAvailableMs(period: p) {
                earliestSec = ms / 1000.0
            } else {
                earliestSec = self.sourceCandles.first?.time ?? (nowSec - 30 * 86_400)
            }
            guard !Task.isCancelled, self.barReplayActive else { return }
            let minSec = earliestSec + p.seconds * 35.0
            let maxSec = max(minSec + p.seconds, nowSec - p.seconds * 25.0)
            let randomCursor = Double.random(in: minSec...maxSec)
            self.barReplayCursorTime = randomCursor
            self.loadFreeReplayWindow(aroundCursorTime: randomCursor, targetPeriod: p, pineScripts: pineScripts)
        }
    }

    /// Jumps replay to any user-selected calendar date/time; uses local SSD full-history first, then OKX historical fallback.
    func pickReplayDate(_ date: Date, pineScripts: [PineUserScript]) {
        let target = min(date.timeIntervalSince1970, Date().timeIntervalSince1970)
        if replayPayload != nil {
            let src = sourceCandles
            guard !src.isEmpty else { return }
            let idx = Self.indexAtOrBefore(cursorCloseTime: target + effectivePeriod.seconds, in: src, periodSeconds: effectivePeriod.seconds)
            commitBarReplayCut(at: idx, pineScripts: pineScripts)
            return
        }

        let p = period
        let cur = sourceCandles
        if let first = cur.first?.time, let last = cur.last?.time,
           target >= first + p.seconds * 35 && target <= last + p.seconds {
            let idx = Self.indexAtOrBefore(cursorCloseTime: target + p.seconds, in: cur, periodSeconds: p.seconds)
            commitBarReplayCut(at: idx, pineScripts: pineScripts)
        } else {
            barReplayActive = true
            barReplayPicking = false
            barReplayCursorTime = target + p.seconds
            loadFreeReplayWindow(aroundCursorTime: target + p.seconds, targetPeriod: p, pineScripts: pineScripts)
        }
    }

    /// Unified leftward pagination entry point for normal charts, scissor-pick mode, AND active historical slice replay.
    func loadOlderHistoryForCurrentView(pineScripts: [PineUserScript] = []) {
        if barReplayActive && barReplaySourceCandles != nil {
            extendFreeReplayBackwardIfNeeded(pineScripts: pineScripts)
        } else {
            repo.loadOlderIfNeeded()
            if let oldest = repo.candles.first?.time {
                ensureH4Covers(timeSeconds: oldest)
                ensureHistoricalMondaysCover(aroundSec: oldest)
            }
        }
    }

    /// Fetches a rich historical window centered around `cursorTime`:
    /// 1) 1-2ms read from local SSD `/api/full-history/candles` when cached
    /// 2) Automatic fallback to public OKX `/api/v5/market/history-candles` (~0.4s)
    private func loadFreeReplayWindow(
        aroundCursorTime cursorTime: Double,
        targetPeriod: CandlePeriod,
        pineScripts: [PineUserScript],
        preserveExactCursor: Bool = false
    ) {
        barReplayFetchTask?.cancel()
        barReplayReachedGenesis = false
        barReplayNoDataMessage = nil
        let sym = symbol
        let nowSec = Date().timeIntervalSince1970

        if repo.activeSymbol == sym,
           repo.activePeriod == targetPeriod,
           let first = repo.candles.first?.time,
           let last = repo.candles.last?.time,
           cursorTime >= first + targetPeriod.seconds * 55 && cursorTime <= last + targetPeriod.seconds * 2 {
            barReplaySourceCandles = nil
            barReplayLoading = false
            let idx = Self.indexAtOrBefore(cursorCloseTime: cursorTime, in: repo.candles, periodSeconds: targetPeriod.seconds)
            barReplayIndex = idx
            if !preserveExactCursor || barReplayCursorTime == nil {
                barReplayCursorTime = repo.candles[idx].time + targetPeriod.seconds
            }
            recomputeIndicators()
            recomputePineScripts(pineScripts)
            controller.jumpToLatestKeepingSpacing()
            controller.hasInitializedFit = true
            ensureHistoricalMondaysCover(aroundSec: cursorTime)
            ensureH4Covers(timeSeconds: cursorTime)
            return
        }

        barReplayLoading = true
        let aroundMs = Int64(cursorTime * 1000.0)
        let backSec = targetPeriod.seconds * 360.0
        let fwdSec = targetPeriod.seconds * 360.0
        let startMs = Int64(max(0, cursorTime - backSec) * 1000.0)
        let endMs = Int64(min(nowSec, cursorTime + fwdSec) * 1000.0)

        barReplayFetchTask = Task { [weak self] in
            var resolvedCandles: [Candle] = []
            if !targetPeriod.isDerived, let localRes: FullHistoryCandlesPayload = try? await MonitorAPI.shared.get(
                "/api/full-history/candles",
                query: [
                    URLQueryItem(name: "symbol", value: sym),
                    URLQueryItem(name: "period", value: targetPeriod.rawValue),
                    URLQueryItem(name: "around_ms", value: String(aroundMs)),
                    URLQueryItem(name: "limit", value: "900"),
                ],
                timeout: 4
            ), localRes.source == "local_full_history", localRes.candles.count >= 5 {
                resolvedCandles = localRes.candles.filter(\.isValid).sorted { $0.time < $1.time }
                if let em = localRes.earliestMs, em > 0 {
                    self?.earliestAvailableMsByKey["\(sym.uppercased())|\(targetPeriod.rawValue)"] = em
                }
                if localRes.hasMoreOlder == false {
                    self?.barReplayReachedGenesis = true
                }
            } else {
                resolvedCandles = await MonitorAPI.shared.fetchOkxHistoricalCandles(
                    instId: sym,
                    period: targetPeriod,
                    startMs: startMs,
                    endMs: endMs,
                    maxPages: 6
                )
            }

            guard !Task.isCancelled, let self, self.symbol == sym, self.period == targetPeriod, self.barReplayActive else {
                return
            }
            self.barReplayLoading = false
            let hasCoverage = resolvedCandles.first.map { $0.time + targetPeriod.seconds <= cursorTime + 1.0 } ?? false
            if !resolvedCandles.isEmpty && hasCoverage {
                self.barReplayNoDataMessage = nil
                self.barReplaySourceCandles = resolvedCandles
                let idx = Self.indexAtOrBefore(cursorCloseTime: cursorTime, in: resolvedCandles, periodSeconds: targetPeriod.seconds)
                self.barReplayIndex = idx
                if !preserveExactCursor || self.barReplayCursorTime == nil {
                    self.barReplayCursorTime = resolvedCandles[idx].time + targetPeriod.seconds
                }
                self.recomputeIndicators()
                self.recomputePineScripts(pineScripts)
                self.controller.jumpToLatestKeepingSpacing()
                self.controller.hasInitializedFit = true
                self.ensureHistoricalMondaysCover(aroundSec: cursorTime)
                self.ensureH4Covers(timeSeconds: cursorTime)
            } else {
                // Symbol was not yet listed (or has no candles) at `cursorTime`: keep exact replay timestamp intact
                // without leaking live/future bars, so switching to another symbol continues seamlessly.
                self.barReplaySourceCandles = []
                self.barReplayIndex = 0
                self.barReplayCursorTime = cursorTime
                self.barReplayNoDataMessage = "\(PriceFormatter.shortSymbol(sym)) 在 \(PriceFormatter.shanghaiShort(epochSeconds: cursorTime)) 尚无历史数据"
                self.recomputeIndicators()
                self.recomputePineScripts(pineScripts)
            }
        }
    }

    /// Seamlessly prepends older historical pages when the user pans left during Bar Replay (zero cut-point shift!).
    private func extendFreeReplayBackwardIfNeeded(pineScripts: [PineUserScript] = []) {
        guard replayPayload == nil,
              barReplayActive,
              let buf = barReplaySourceCandles,
              let firstTime = buf.first?.time,
              !barReplayBackwardLoading,
              !barReplayReachedGenesis else { return }

        barReplayBackwardLoading = true
        let sym = symbol
        let p = period
        let beforeMs = Int64(firstTime * 1000.0)
        let startMs = max(0, beforeMs - Int64(p.seconds * 600.0 * 1000.0))

        Task { [weak self] in
            var older: [Candle] = []
            var hitGenesis = false
            if !p.isDerived, let localRes: FullHistoryCandlesPayload = try? await MonitorAPI.shared.get(
                "/api/full-history/candles",
                query: [
                    URLQueryItem(name: "symbol", value: sym),
                    URLQueryItem(name: "period", value: p.rawValue),
                    URLQueryItem(name: "before_ms", value: String(beforeMs)),
                    URLQueryItem(name: "limit", value: "600"),
                ],
                timeout: 4
            ), localRes.source == "local_full_history" {
                older = localRes.candles.filter(\.isValid)
                if localRes.hasMoreOlder == false || older.isEmpty {
                    hitGenesis = true
                }
            } else {
                older = await MonitorAPI.shared.fetchOkxHistoricalCandles(
                    instId: sym,
                    period: p,
                    startMs: startMs,
                    endMs: beforeMs - 1,
                    maxPages: 3
                )
                if older.isEmpty {
                    hitGenesis = true
                }
            }

            guard let self else { return }
            self.barReplayBackwardLoading = false
            guard self.symbol == sym, self.period == p, self.barReplayActive,
                  let current = self.barReplaySourceCandles else { return }
            if hitGenesis {
                self.barReplayReachedGenesis = true
            }
            guard !older.isEmpty else { return }

            let (merged, nextIdx) = Self.prependCandlesPreservingCut(
                existing: current,
                older: older,
                cursorCloseTime: self.barReplayCursorTime,
                fallbackIndex: self.barReplayIndex,
                periodSeconds: p.seconds
            )
            guard merged.count > current.count else { return }
            self.barReplaySourceCandles = merged
            self.barReplayIndex = nextIdx
            if let newOldest = merged.first?.time {
                self.ensureHistoricalMondaysCover(aroundSec: newOldest)
                self.ensureH4Covers(timeSeconds: newOldest)
            }
            self.recomputeIndicators()
            if !pineScripts.isEmpty {
                self.recomputePineScripts(pineScripts)
            }
        }
    }

    /// Quietly extends `barReplaySourceCandles` forward when playing near the tail of a fetched historical slice.
    private func extendFreeReplayForwardIfNeeded() {
        guard replayPayload == nil,
              barReplayActive,
              let buf = barReplaySourceCandles,
              !buf.isEmpty,
              !barReplayForwardLoading,
              barReplayIndex >= buf.count - 45 else { return }

        let lastTime = buf[buf.count - 1].time
        let nowSec = Date().timeIntervalSince1970
        guard nowSec - lastTime > period.seconds * 2 else { return }

        barReplayForwardLoading = true
        let sym = symbol
        let p = period
        let afterMs = Int64(lastTime * 1000.0)
        let startMs = Int64((lastTime - p.seconds * 2) * 1000.0)
        let endMs = Int64(min(nowSec, lastTime + p.seconds * 360.0) * 1000.0)

        Task { [weak self] in
            var more: [Candle] = []
            if !p.isDerived, let localRes: FullHistoryCandlesPayload = try? await MonitorAPI.shared.get(
                "/api/full-history/candles",
                query: [
                    URLQueryItem(name: "symbol", value: sym),
                    URLQueryItem(name: "period", value: p.rawValue),
                    URLQueryItem(name: "after_ms", value: String(afterMs)),
                    URLQueryItem(name: "limit", value: "500"),
                ],
                timeout: 4
            ), localRes.source == "local_full_history", !localRes.candles.isEmpty {
                more = localRes.candles.filter(\.isValid)
            } else {
                more = await MonitorAPI.shared.fetchOkxHistoricalCandles(
                    instId: sym,
                    period: p,
                    startMs: startMs,
                    endMs: endMs,
                    maxPages: 3
                )
            }
            guard let self else { return }
            self.barReplayForwardLoading = false
            guard self.symbol == sym, self.period == p, self.barReplayActive,
                  var current = self.barReplaySourceCandles, !more.isEmpty else { return }
            var byTime: [Double: Candle] = [:]
            for c in current { byTime[c.time] = c }
            for c in more { byTime[c.time] = c }
            current = byTime.values.sorted { $0.time < $1.time }
            self.barReplaySourceCandles = current
            if let cursor = self.barReplayCursorTime {
                self.barReplayIndex = Self.indexAtOrBefore(cursorCloseTime: cursor, in: current, periodSeconds: p.seconds)
            }
        }
    }

    private func ensureHistoricalMondaysCover(aroundSec: Double) {
        guard replayPayload == nil else { return }
        let targetMs = Int64(aroundSec * 1000.0)
        let covered = historicalMondays.contains { Int64($0.startMs) <= targetMs && Int64($0.expiresMs) >= targetMs }
        if covered { return }

        let sym = symbol
        let fromMs = targetMs - Int64(45 * 86_400 * 1000)
        let toMs = min(Int64(Date().timeIntervalSince1970 * 1000), targetMs + Int64(60 * 86_400 * 1000))
        Task { [weak self] in
            if let res: MondayWeeklyLevelsPayload = try? await MonitorAPI.shared.get(
                "/api/monday-fib/weekly-levels",
                query: [
                    URLQueryItem(name: "symbol", value: sym),
                    URLQueryItem(name: "from_ms", value: String(fromMs)),
                    URLQueryItem(name: "to_ms", value: String(toMs)),
                ]
            ) {
                guard let self, self.symbol == sym else { return }
                var merged: [String: MondayLevelsPayload] = [:]
                for w in self.historicalMondays { merged[w.week] = w }
                for w in res.weeks { merged[w.week] = w }
                self.historicalMondays = merged.values.sorted { $0.startMs < $1.startMs }
            }
        }
    }

    /// Strategy Trade Replay: jumps to 24 bars before trade entry and auto-plays through entry & exit!
    func startStrategyTradeAutoPlay(pineScripts: [PineUserScript]) {
        guard let replay = replayPayload else { return }
        let src = replay.candles
        guard !src.isEmpty else { return }
        let entrySec = (replay.backtestTrade.entryStartMs ?? replay.backtestTrade.entryMs) / 1000.0
        var entryIdx = src.firstIndex(where: { $0.time >= entrySec }) ?? max(0, src.count / 2)
        entryIdx = max(0, min(entryIdx, src.count - 1))
        let startIdx = max(min(20, entryIdx), entryIdx - 24)
        commitBarReplayCut(at: startIdx, pineScripts: pineScripts)
        startBarReplayPlayback(pineScripts: pineScripts)
    }

    func toggleBarReplayPlay(pineScripts: [PineUserScript]) {
        if barReplayPlaying {
            stopBarReplayPlayback()
        } else {
            let total = sourceCandles.count
            guard total > 1 else { return }
            if barReplayPicking {
                if replayPayload != nil {
                    startStrategyTradeAutoPlay(pineScripts: pineScripts)
                    return
                }
                commitBarReplayCut(at: max(15, Int(Double(total) * 0.65)), pineScripts: pineScripts)
            } else if barReplayIndex >= total - 1 {
                if replayPayload != nil {
                    startStrategyTradeAutoPlay(pineScripts: pineScripts)
                    return
                }
                commitBarReplayCut(at: min(30, total - 1), pineScripts: pineScripts)
            }
            startBarReplayPlayback(pineScripts: pineScripts)
        }
    }

    /// TradingView-exact replay viewport preservation:
    /// - NEVER snaps or resets user's pan/zoom layout when a new bar plays!
    /// - If user scrolled away to inspect history (`offset < 0`) OR has generous blank space on the right (`offset > 5`),
    ///   keep the visible canvas pinned motionless so new bars naturally grow rightward.
    /// - Only gently pans 1 bar left once the latest replayed bar approaches the right price-axis margin (`0 <= offset <= 5`).
    private func advanceReplayBar(to nextIndex: Int, pineScripts: [PineUserScript]) {
        let src = sourceCandles
        guard nextIndex >= 0, nextIndex < src.count, nextIndex != barReplayIndex else { return }
        let oldIdx = max(0, min(barReplayIndex, src.count - 1))
        let oldLastTime = src[oldIdx].time
        let newLastTime = src[nextIndex].time
        let deltaBars = CGFloat((newLastTime - oldLastTime) / max(1.0, effectivePeriod.seconds))
        let prevOffset = controller.rightOffsetBars

        barReplayIndex = nextIndex
        barReplayCursorTime = newLastTime + effectivePeriod.seconds

        if prevOffset < 0 || prevOffset > 5.0 {
            // Keep screen-space bar X positions completely anchored — zero jump, zero layout reset!
            controller.rightOffsetBars = prevOffset - deltaBars
        }
        // When 0 <= prevOffset <= 5.0, keeping `rightOffsetBars` unchanged softly slides 1 bar left to keep the growing candle visible.

        recomputeIndicators()
        recomputePineScripts(pineScripts)
        extendFreeReplayForwardIfNeeded()
    }

    func stepBarReplay(by delta: Int, pineScripts: [PineUserScript]) {
        let total = sourceCandles.count
        guard total > 0, !barReplayPicking else { return }
        stopBarReplayPlayback()
        let next = max(0, min(total - 1, barReplayIndex + delta))
        advanceReplayBar(to: next, pineScripts: pineScripts)
    }

    func jumpBarReplayToEnd(pineScripts: [PineUserScript]) {
        stopBarReplayPlayback()
        barReplayPicking = false
        barReplayNoDataMessage = nil
        if replayPayload == nil && (barReplaySourceCandles != nil || repo.activeSymbol != symbol || repo.activePeriod != period) {
            // Restore live candles when jumping to real-time end
            barReplaySourceCandles = nil
            repo.switchTo(symbol: symbol, period: period)
        }
        let src = sourceCandles
        barReplayIndex = max(0, src.count - 1)
        barReplayCursorTime = src.last.map { $0.time + effectivePeriod.seconds }
        recomputeIndicators()
        recomputePineScripts(pineScripts)
        controller.jumpToLatestKeepingSpacing()
    }

    func exitBarReplay(pineScripts: [PineUserScript]) {
        stopBarReplayPlayback()
        barReplayFetchTask?.cancel()
        barReplayActive = false
        barReplayPicking = false
        barReplayCursorTime = nil
        barReplayNoDataMessage = nil
        let hadCustomBuf = (barReplaySourceCandles != nil)
        barReplaySourceCandles = nil
        barReplayLoading = false
        if hadCustomBuf || repo.activeSymbol != symbol || repo.activePeriod != period || repo.candles.isEmpty {
            repo.switchTo(symbol: symbol, period: period)
        }
        recomputeIndicators()
        recomputePineScripts(pineScripts)
    }

    private func startBarReplayPlayback(pineScripts: [PineUserScript]) {
        stopBarReplayPlayback()
        barReplayPlaying = true
        barReplayTask = Task { [weak self] in
            while !Task.isCancelled {
                guard let self, self.barReplayPlaying else { break }
                let delayMs = max(60, Int(1000.0 / max(0.25, self.barReplaySpeed)))
                try? await Task.sleep(for: .milliseconds(delayMs))
                guard !Task.isCancelled, self.barReplayPlaying else { break }
                let total = self.sourceCandles.count
                if self.barReplayIndex >= total - 1 {
                    self.barReplayPlaying = false
                    break
                }
                self.advanceReplayBar(to: self.barReplayIndex + 1, pineScripts: pineScripts)
            }
        }
    }

    private func stopBarReplayPlayback() {
        barReplayTask?.cancel()
        barReplayTask = nil
        barReplayPlaying = false
    }

    func recomputeIndicators(cloudSignals: [CloudSignalItem]? = nil, settings: IndicatorSettings? = nil) {
        if let cloudSignals {
            cachedCloudSignals = cloudSignals
        }
        if let settings {
            indicatorSettings = settings
        }
        let bars = visibleCandles
        let cfg = overlayConfig
        let next = ComputedIndicators.compute(
            candles: bars,
            period: effectivePeriod,
            needMA: cfg.showAverages,
            needCloud: cfg.showCloud,
            maSettings: indicatorSettings.dualMA
        )
        if next.fingerprint != indicators.fingerprint {
            indicators = next
        }

        // Compute native 1:1 SPIKE Cloud V1.9 snapshot (strictly causal on visibleCandles & barReplayCutoffTime)
        if cfg.showCloud && cfg.showV19Plans {
            ensureCloudPlanAuxCandlesIfNeeded()
        }
        var backendWeeks = effectiveHistoricalMondays
        if let cur = effectiveMondayLevels, !backendWeeks.contains(where: { $0.week == cur.week }) {
            backendWeeks.append(cur)
        }
        let mergedH1 = auxCloudH1Candles.isEmpty ? auxH1Candles : auxCloudH1Candles
        let v19 = SpikeCloudV19Engine.compute(
            symbol: symbol,
            candles: bars,
            period: effectivePeriod,
            backendWeeks: backendWeeks,
            backendCloudSignals: cachedCloudSignals,
            h4Candles: h4TrendCandles,
            h1Candles: mergedH1,
            m15Candles: auxCloudM15Candles,
            settings: indicatorSettings.cloudV19,
            cutoffTime: barReplayCutoffTime
        )
        if v19.fingerprint != cloudV19.fingerprint {
            cloudV19 = v19
        }

        // Precompute merged month-first-week ranges off the 120Hz canvas draw hot-path
        // (shared by MonthFib overlay AND Playbook V3.0 on 12H / 1D / 1W timeframes).
        let needMonthRanges = (cfg.showMonthFib || (cfg.showPlaybookModelsV3 && PlaybookModelV3Engine.rangeScope(for: effectivePeriod) == .monthlyFirstWeek)) && replayPayload == nil
        if needMonthRanges {
            let monthSourceBars = (effectivePeriod == .w1 && !h4TrendCandles.isEmpty) ? h4TrendCandles : bars
            let monthSourcePeriod: CandlePeriod = (effectivePeriod == .w1 && !h4TrendCandles.isEmpty) ? .h4 : effectivePeriod
            cachedMergedMonthRanges = LevelProjection.mergedMonthRanges(
                candles: monthSourceBars,
                period: monthSourcePeriod,
                authoritative: effectiveMonthRanges,
                settings: indicatorSettings.monthFib,
                cutoffTime: barReplayCutoffTime
            )
        } else if !cachedMergedMonthRanges.isEmpty {
            cachedMergedMonthRanges = []
        }

        let nowSecForPm = Date().timeIntervalSince1970

        // 1) Archived V1.0 Playbook Model Annotations (M1 / M3 + live radar only, completely isolated)
        if cfg.showPlaybookModelsV1 && replayPayload == nil {
            if effectivePeriod != .h1 && mergedH1.isEmpty {
                ensurePlaybookAuxH1IfNeeded()
            }
            let h1Source = (effectivePeriod == .h1) ? bars : mergedH1
            let lastH1Live: Bool = {
                guard barReplayCutoffTime == nil, let last = h1Source.last else { return false }
                return (last.time + 3600.0) > nowSecForPm + 1.0
            }()
            let pm1 = PlaybookModelEngine.computeV1Legacy(
                symbol: symbol,
                h1Candles: h1Source,
                weeks: v19.weeks,
                isLastH1BarLive: lastH1Live,
                cutoffTime: barReplayCutoffTime
            )
            if pm1.fingerprint != playbookModelsV1.fingerprint {
                playbookModelsV1 = pm1
            }
        } else if !playbookModelsV1.fingerprint.isEmpty {
            playbookModelsV1 = .empty
        }

        // 2) Preserved V2.0 Playbook Model Annotations (Full M1–M4 historical Mode B + live causal radar, untouched)
        if cfg.showPlaybookModels && replayPayload == nil {
            if effectivePeriod != .h1 && mergedH1.isEmpty {
                ensurePlaybookAuxH1IfNeeded()
            }
            let h1Source = (effectivePeriod == .h1) ? bars : mergedH1
            let lastH1Live: Bool = {
                guard barReplayCutoffTime == nil, let last = h1Source.last else { return false }
                return (last.time + 3600.0) > nowSecForPm + 1.0
            }()
            let pm = PlaybookModelEngine.compute(
                symbol: symbol,
                h1Candles: h1Source,
                weeks: v19.weeks,
                trendlines: v19.trendlines,
                btcH1Candles: btcBenchmarkH1,
                isLastH1BarLive: lastH1Live,
                cutoffTime: barReplayCutoffTime
            )
            if pm.fingerprint != playbookModels.fingerprint {
                playbookModels = pm
            }
        } else if !playbookModels.fingerprint.isEmpty {
            playbookModels = .empty
        }

        // 3) Independent V3.0 Playbook Model Annotations (Causal 2/2 Swing MSB + Outer SD + 30% 15m Deep Reject + Multi-TF)
        if cfg.showPlaybookModelsV3 && replayPayload == nil {
            let v3Scope = PlaybookModelV3Engine.rangeScope(for: effectivePeriod)
            let isUltraFine = (effectivePeriod == .m1 || effectivePeriod == .m3 || effectivePeriod == .m5)
            if v3Scope == .weeklyMonday {
                if effectivePeriod != .m15 && auxCloudM15Candles.isEmpty {
                    ensurePlaybookV3AuxM15IfNeeded()
                }
                if isUltraFine && auxCloudM15Candles.isEmpty && mergedH1.isEmpty {
                    ensurePlaybookAuxH1IfNeeded()
                }
            }

            let (evalBarsV3, evalPeriodV3): ([Candle], CandlePeriod) = {
                if isUltraFine {
                    if !auxCloudM15Candles.isEmpty { return (auxCloudM15Candles, .m15) }
                    if !mergedH1.isEmpty { return (mergedH1, .h1) }
                }
                return (bars, effectivePeriod)
            }()

            let lastV3Live: Bool = {
                guard barReplayCutoffTime == nil, let last = evalBarsV3.last else { return false }
                return (last.time + evalPeriodV3.seconds) > nowSecForPm + 1.0
            }()

            let pm3 = PlaybookModelV3Engine.compute(
                symbol: symbol,
                chartPeriod: effectivePeriod,
                evalCandles: evalBarsV3,
                evalPeriod: evalPeriodV3,
                m15Candles: effectivePeriod == .m15 ? bars : auxCloudM15Candles,
                weeks: v19.weeks,
                monthRanges: cachedMergedMonthRanges.isEmpty ? effectiveMonthRanges : cachedMergedMonthRanges,
                trendlines: v19.trendlines,
                btcH1Candles: btcBenchmarkH1,
                settings: indicatorSettings.playbookV3,
                isLastEvalBarLive: lastV3Live,
                cutoffTime: barReplayCutoffTime
            )
            if pm3.fingerprint != playbookModelsV3.fingerprint {
                playbookModelsV3 = pm3
            }
        } else if !playbookModelsV3.fingerprint.isEmpty {
            playbookModelsV3 = .empty
        }

        // Compute native 1:1 "做单指标 V3.0" only when toggled ON (zero idle overhead)
        if cfg.showOrderSignalV3 {
            ensureOrderSignalAuxCandlesIfNeeded()
            let os3 = OrderSignalV3Engine.compute(
                symbol: symbol,
                candles: bars,
                period: effectivePeriod,
                m5Candles: auxM5Candles,
                h1Candles: auxH1Candles,
                settings: indicatorSettings.orderSignalV3,
                cutoffTime: barReplayCutoffTime
            )
            if os3.fingerprint != orderSignalV3.fingerprint {
                orderSignalV3 = os3
            }
        } else if !orderSignalV3.fingerprint.isEmpty {
            orderSignalV3 = .empty
        }

        // Strict causal `barstate.isconfirmed` parity for live vs Bar Replay charts
        let nowSec = Date().timeIntervalSince1970
        let isLastBarLive: Bool = {
            guard barReplayCutoffTime == nil, replayPayload == nil, let last = bars.last else { return false }
            return (last.time + effectivePeriod.seconds) > nowSec + 1.0
        }()

        // 1) 动能指标 1.0
        if cfg.showMomentumV1 {
            let mv1 = MomentumV1Engine.compute(
                candles: bars,
                period: effectivePeriod,
                settings: indicatorSettings.momentumV1,
                cutoffTime: barReplayCutoffTime
            )
            if mv1.fingerprint != momentumV1.fingerprint {
                momentumV1 = mv1
            }
        } else if !momentumV1.fingerprint.isEmpty {
            momentumV1 = .empty
        }

        // 2) SPIKE 强劲爆发 V1
        if cfg.showSpikeBurstV1 {
            let bv1 = SpikeBurstV1Engine.compute(
                candles: bars,
                period: effectivePeriod,
                settings: indicatorSettings.spikeBurstV1,
                cutoffTime: barReplayCutoffTime,
                isLastBarLive: isLastBarLive
            )
            if bv1.fingerprint != spikeBurstV1.fingerprint {
                spikeBurstV1 = bv1
            }
        } else if !spikeBurstV1.fingerprint.isEmpty {
            spikeBurstV1 = .empty
        }

        // 3) SPIKE V9 · 标的量能时段过滤
        if cfg.showSpikeBurstV9 {
            let bv9 = SpikeBurstV9Engine.compute(
                symbol: symbol,
                candles: bars,
                period: effectivePeriod,
                settings: indicatorSettings.spikeBurstV9,
                cutoffTime: barReplayCutoffTime,
                isLastBarLive: isLastBarLive
            )
            if bv9.fingerprint != spikeBurstV9.fingerprint {
                spikeBurstV9 = bv9
            }
        } else if !spikeBurstV9.fingerprint.isEmpty {
            spikeBurstV9 = .empty
        }

        // 4) SPIKE V13.1 · 回踩再突破 (with on-demand HTF auxiliary candles)
        if cfg.showSpikeBurstV131 {
            ensureV131AuxCandlesIfNeeded()
            let aux = V131AuxCandles(
                m5: effectivePeriod == .m5 ? bars : auxM5Candles,
                m15: effectivePeriod == .m15 ? bars : auxCloudM15Candles,
                h1: effectivePeriod == .h1 ? bars : mergedH1,
                h4: effectivePeriod == .h4 ? bars : h4TrendCandles,
                d1: effectivePeriod == .d1 ? bars : auxD1Candles
            )
            let bv131 = SpikeBurstV131Engine.compute(
                symbol: symbol,
                candles: bars,
                period: effectivePeriod,
                aux: aux,
                settings: indicatorSettings.spikeBurstV131,
                cutoffTime: barReplayCutoffTime,
                isLastBarLive: isLastBarLive
            )
            if bv131.fingerprint != spikeBurstV131.fingerprint {
                spikeBurstV131 = bv131
            }
        } else if !spikeBurstV131.fingerprint.isEmpty {
            spikeBurstV131 = .empty
        }

        // 5) 翻身版本 V1-2025-07-06
        if cfg.showFanshenV1 {
            let fv1 = FanshenV1Engine.compute(
                candles: bars,
                period: effectivePeriod,
                settings: indicatorSettings.fanshenV1,
                cutoffTime: barReplayCutoffTime
            )
            if fv1.fingerprint != fanshenV1.fingerprint {
                fanshenV1 = fv1
            }
        } else if !fanshenV1.fingerprint.isEmpty {
            fanshenV1 = .empty
        }

        // 6) 随机指数 (Stochastic)
        if cfg.showStochastic {
            let st = StochasticEngine.compute(
                candles: bars,
                period: effectivePeriod,
                settings: indicatorSettings.stochastic,
                cutoffTime: barReplayCutoffTime
            )
            if st.fingerprint != stochastic.fingerprint {
                stochastic = st
            }
        } else if !stochastic.fingerprint.isEmpty {
            stochastic = .empty
        }

        // 7) 资金费率 · Bybit BTCUSD（任意币种共用，回放严格截断）
        if cfg.showBybitFunding {
            let fundingStore = BybitFundingRateStore.shared
            let earliestNeed = bars.first?.time ?? (Date().timeIntervalSince1970 - 60 * 86_400)
            fundingStore.ensureCoverage(earliestNeededSec: earliestNeed)
            let bf = BybitFundingAligner.align(
                candles: bars,
                period: effectivePeriod,
                records: fundingStore.records,
                predictedRatePct: fundingStore.predictedRatePct,
                cutoffTime: barReplayCutoffTime,
                statusMessage: fundingStore.lastStatusMessage
            )
            if bf.fingerprint != bybitFunding.fingerprint {
                bybitFunding = bf
            }
        } else if !bybitFunding.fingerprint.isEmpty {
            bybitFunding = .empty
        }
    }

    func ensureV131AuxCandlesIfNeeded(force: Bool = false) {
        guard overlayConfig.showSpikeBurstV131 else { return }
        let target = symbol
        let req = SpikeBurstV131Engine.requiredAuxPeriods(for: effectivePeriod, settings: indicatorSettings.spikeBurstV131)
        var missing: [CandlePeriod] = []
        for p in req where p != effectivePeriod {
            let key = "\(target)|\(p.rawValue)"
            if !force && auxV131FetchedKeys.contains(key) { continue }
            switch p {
            case .m5 where !auxM5Candles.isEmpty: continue
            case .m15 where auxCloudM15Candles.count >= 1200: continue
            case .h1 where !auxH1Candles.isEmpty || !auxCloudH1Candles.isEmpty: continue
            case .h4 where !h4TrendCandles.isEmpty: continue
            case .d1 where !auxD1Candles.isEmpty: continue
            default: missing.append(p)
            }
        }
        guard !missing.isEmpty else { return }
        for p in missing { auxV131FetchedKeys.insert("\(target)|\(p.rawValue)") }
        auxV131Task?.cancel()
        let endSec = barReplayCursorTime ?? Date().timeIntervalSince1970
        let endMs = Int64(endSec * 1000)
        auxV131Task = Task { [weak self] in
            var fetchedMap: [CandlePeriod: [Candle]] = [:]
            for p in missing {
                let spanDays: Int64
                let maxPages: Int
                switch p {
                case .m5: spanDays = 10; maxPages = 12
                case .m15: spanDays = 20; maxPages = 22 // ~1920 15m bars (> 1200 contiguous needed by 5m EMA120)
                case .h1: spanDays = 90; maxPages = 10
                case .h4: spanDays = 300; maxPages = 10
                case .d1: spanDays = 730; maxPages = 8
                default: spanDays = 60; maxPages = 8
                }
                let startMs = endMs - spanDays * 86_400 * 1000
                let bars = await MonitorAPI.shared.fetchOkxHistoricalCandles(
                    instId: target, period: p, startMs: startMs, endMs: endMs, maxPages: maxPages
                )
                if Task.isCancelled { return }
                if !bars.isEmpty { fetchedMap[p] = bars }
            }
            guard !Task.isCancelled, let self, self.symbol == target, !fetchedMap.isEmpty else { return }
            for (p, bars) in fetchedMap {
                switch p {
                case .m5: self.auxM5Candles = bars
                case .m15: self.auxCloudM15Candles = bars
                case .h1: self.auxH1Candles = bars
                case .h4: if self.h4TrendCandles.isEmpty { self.h4TrendCandles = bars }
                case .d1: self.auxD1Candles = bars
                default: break
                }
            }
            self.recomputeIndicators()
        }
    }

    func ensureCloudPlanAuxCandlesIfNeeded(force: Bool = false) {
        let tf = indicatorSettings.cloudV19.planTimeframe
        guard tf == .h1 || tf == .m15 else { return }
        // No extra fetch needed when the active chart timeframe is already equal to or finer than target
        guard effectivePeriod.seconds > tf.seconds + 1e-6 else { return }
        let target = symbol
        if tf == .h1 && !force && auxCloudH1Symbol == target && (!auxCloudH1Candles.isEmpty || !auxH1Candles.isEmpty) {
            return
        }
        if tf == .m15 && !force && auxCloudM15Symbol == target && !auxCloudM15Candles.isEmpty {
            return
        }
        if tf == .h1 { auxCloudH1Symbol = target } else { auxCloudM15Symbol = target }
        auxCloudTask?.cancel()
        let endSec = barReplayCursorTime ?? Date().timeIntervalSince1970
        let endMs = Int64(endSec * 1000)
        auxCloudTask = Task { [weak self] in
            let fetched: [Candle]
            if tf == .h1 {
                let startMs = endMs - Int64(90 * 86_400 * 1000) // ~90d (2160 1H bars)
                fetched = await MonitorAPI.shared.fetchOkxHistoricalCandles(instId: target, period: .h1, startMs: startMs, endMs: endMs, maxPages: 8)
            } else {
                let startMs = endMs - Int64(45 * 86_400 * 1000) // ~45d (4320 15m bars)
                fetched = await MonitorAPI.shared.fetchOkxHistoricalCandles(instId: target, period: .m15, startMs: startMs, endMs: endMs, maxPages: 15)
            }
            guard !Task.isCancelled, let self, self.symbol == target else { return }
            if !fetched.isEmpty {
                if tf == .h1 {
                    self.auxCloudH1Candles = fetched
                } else {
                    self.auxCloudM15Candles = fetched
                }
                self.recomputeIndicators()
            }
        }
    }

    /// Lightweight on-demand 1H history fetch for SPIKE Model Annotations V1.0 / V2.0 (and V3.0 ultra-fine fallback).
    func ensurePlaybookAuxH1IfNeeded(force: Bool = false) {
        let needForAny = overlayConfig.showPlaybookModels || overlayConfig.showPlaybookModelsV1 || overlayConfig.showPlaybookModelsV3
        guard needForAny, effectivePeriod != .h1 else { return }
        let target = symbol
        if !force && auxPlaybookH1Symbol == target && (!auxH1Candles.isEmpty || !auxCloudH1Candles.isEmpty) {
            return
        }
        auxPlaybookH1Symbol = target
        auxPlaybookH1Task?.cancel()
        let endSec = barReplayCursorTime ?? Date().timeIntervalSince1970
        let endMs = Int64(endSec * 1000)
        auxPlaybookH1Task = Task { [weak self] in
            let startMs = endMs - Int64(90 * 86_400 * 1000) // ~90d (2160 1H bars)
            let fetched = await MonitorAPI.shared.fetchOkxHistoricalCandles(
                instId: target, period: .h1, startMs: startMs, endMs: endMs, maxPages: 8
            )
            guard !Task.isCancelled, let self, self.symbol == target, !fetched.isEmpty else { return }
            self.auxH1Candles = fetched
            self.recomputeIndicators()
        }
    }

    /// Lightweight on-demand 15m history fetch for SPIKE Model Annotations V3.0 so 1H/30m charts pin exact 15m deep-rejection markers.
    func ensurePlaybookV3AuxM15IfNeeded(force: Bool = false) {
        guard overlayConfig.showPlaybookModelsV3,
              effectivePeriod != .m15,
              PlaybookModelV3Engine.rangeScope(for: effectivePeriod) == .weeklyMonday else { return }
        let target = symbol
        if !force && auxPlaybookV3M15Symbol == target && !auxCloudM15Candles.isEmpty {
            return
        }
        auxPlaybookV3M15Symbol = target
        auxPlaybookV3M15Task?.cancel()
        let endSec = barReplayCursorTime ?? Date().timeIntervalSince1970
        let endMs = Int64(endSec * 1000)
        auxPlaybookV3M15Task = Task { [weak self] in
            let startMs = endMs - Int64(21 * 86_400 * 1000) // ~21d (~2016 15m bars -> covers recent 3 weeks cleanly)
            let fetched = await MonitorAPI.shared.fetchOkxHistoricalCandles(
                instId: target, period: .m15, startMs: startMs, endMs: endMs, maxPages: 8
            )
            guard !Task.isCancelled, let self, self.symbol == target, !fetched.isEmpty else { return }
            self.auxCloudM15Candles = fetched
            self.recomputeIndicators()
        }
    }

    func ensureOrderSignalAuxCandlesIfNeeded(force: Bool = false) {
        guard overlayConfig.showOrderSignalV3 else { return }
        let target = symbol
        if !force && auxOrderSignalSymbol == target && (!auxH1Candles.isEmpty || effectivePeriod == .h1) && (!auxM5Candles.isEmpty || effectivePeriod == .m5) {
            return
        }
        auxOrderSignalSymbol = target
        auxOrderSignalTask?.cancel()
        let needM5 = (effectivePeriod != .m5)
        let needH1 = (effectivePeriod != .h1)
        auxOrderSignalTask = Task { [weak self] in
            let nowMs = Int64(Date().timeIntervalSince1970 * 1000)
            let m5StartMs = nowMs - Int64(14 * 86_400 * 1000)  // ~4000 5m bars (~14d) for 5m/10m/15m SAR & EMA55
            let h1StartMs = nowMs - Int64(90 * 86_400 * 1000)  // ~2160 1H bars (~90d) for 60m EMA60 & EMA144

            async let m5Fetched: [Candle] = needM5
                ? await MonitorAPI.shared.fetchOkxHistoricalCandles(instId: target, period: .m5, startMs: m5StartMs, endMs: nowMs, maxPages: 14)
                : []
            async let h1Fetched: [Candle] = needH1
                ? await MonitorAPI.shared.fetchOkxHistoricalCandles(instId: target, period: .h1, startMs: h1StartMs, endMs: nowMs, maxPages: 8)
                : []
            let (m5, h1) = await (m5Fetched, h1Fetched)
            guard !Task.isCancelled, let self, self.symbol == target else { return }
            if needM5 && !m5.isEmpty { self.auxM5Candles = m5 }
            if needH1 && !h1.isEmpty { self.auxH1Candles = h1 }
            self.recomputeIndicators()
        }
    }

    func recomputePineScripts(_ scripts: [PineUserScript]) {
        let bars = visibleCandles
        let active = scripts.filter(\.enabled)
        guard !active.isEmpty, !bars.isEmpty else {
            if !pineResults.isEmpty { pineResults = [] }
            return
        }
        pineResults = active.map { PineScriptEngine.evaluate(script: $0, candles: bars) }
    }

    func addDrawing(_ item: ChartDrawingItem) {
        drawings.append(item)
        controller.selectedDrawingId = item.id
        DrawingStore.shared.save(drawings, for: symbol)
    }

    func updateDrawing(_ item: ChartDrawingItem, persist: Bool = true) {
        guard let idx = drawings.firstIndex(where: { $0.id == item.id }) else { return }
        drawings[idx] = item
        if persist {
            DrawingStore.shared.save(drawings, for: symbol)
        }
    }

    func duplicateDrawing(_ item: ChartDrawingItem) {
        let priceBump = max(abs(item.points.first?.price ?? 1) * 0.008, 1e-6)
        let cloned = ChartDrawingItem(
            id: UUID().uuidString,
            type: item.type,
            points: item.points.map { DrawingPoint(time: $0.time, price: $0.price + priceBump) },
            colorHex: item.colorHex,
            lineWidth: item.lineWidth,
            lineStyle: item.lineStyle,
            extendRight: item.extendRight,
            text: item.text,
            fibSettings: item.fibSettings
        )
        addDrawing(cloned)
    }

    func persistDrawings() {
        DrawingStore.shared.save(drawings, for: symbol)
    }

    func undoLastDrawing() {
        guard !drawings.isEmpty else { return }
        drawings.removeLast()
        DrawingStore.shared.save(drawings, for: symbol)
    }

    func deleteDrawing(id: String?) {
        guard let id else { return }
        drawings.removeAll { $0.id == id }
        if controller.selectedDrawingId == id { controller.selectedDrawingId = nil }
        DrawingStore.shared.save(drawings, for: symbol)
    }

    func clearDrawings() {
        drawings.removeAll()
        controller.selectedDrawingId = nil
        DrawingStore.shared.save(drawings, for: symbol)
    }

    func loadSymbolContext(force: Bool = false) {
        let target = symbol
        if !force && contextSymbol == target { return }
        contextSymbol = target
        contextTask?.cancel()
        h4HistoryTask?.cancel()
        auxOrderSignalTask?.cancel()
        auxOrderSignalSymbol = ""
        auxM5Candles = []
        auxH1Candles = []
        h4ReachedOldest = false
        h4ExtendingOlder = false
        // Progressive multi-year native 4H history fetch (up to ~4+ years / 9000 bars)
        // so EVERY historical 4H trendline renders across the entire chart history.
        h4HistoryTask = Task { [weak self] in
            let nowMs = Int64(Date().timeIntervalSince1970 * 1000)
            let batchSpanMs = Int64(300 * 86_400 * 1000) // ~1800 4H bars per 6-page batch
            async let recentH4: MondayCandlesPayload? = try? await MonitorAPI.shared.get(
                "/api/monday-fib/candles",
                query: [
                    URLQueryItem(name: "symbol", value: target),
                    URLQueryItem(name: "period", value: "4H"),
                    URLQueryItem(name: "wait_ms", value: "1500"),
                ]
            )
            async let batch1: [Candle] = await MonitorAPI.shared.fetchOkxHistoricalCandles(
                instId: target,
                period: .h4,
                startMs: nowMs - batchSpanMs,
                endMs: nowMs,
                maxPages: 6
            )
            let (rec, firstDeep) = await (recentH4, batch1)
            guard !Task.isCancelled, let self, self.symbol == target else { return }

            var byTime: [Double: Candle] = [:]
            for c in firstDeep { byTime[c.time] = c }
            for c in (rec?.candles ?? []) { byTime[c.time] = c }
            var merged = byTime.values.sorted { $0.time < $1.time }
            if !merged.isEmpty {
                self.h4TrendCandles = merged
                self.recomputeIndicators()
            }

            // Quietly continue backfilling deeper multi-year 4H history (up to 4 additional batches -> ~9000 4H bars / ~4.1 years)
            for _ in 0..<4 {
                guard !Task.isCancelled, self.symbol == target, let oldestSec = merged.first?.time else { return }
                let endMs = Int64(oldestSec * 1000.0)
                let startMs = max(0, endMs - batchSpanMs)
                let older = await MonitorAPI.shared.fetchOkxHistoricalCandles(
                    instId: target,
                    period: .h4,
                    startMs: startMs,
                    endMs: endMs,
                    maxPages: 6
                )
                guard !Task.isCancelled, self.symbol == target else { return }
                let prevCount = byTime.count
                for c in older { byTime[c.time] = c }
                if byTime.count == prevCount {
                    self.h4ReachedOldest = true
                    break
                }
                merged = byTime.values.sorted { $0.time < $1.time }
                self.h4TrendCandles = merged
                self.recomputeIndicators()
            }
        }
        contextTask = Task { [weak self] in
            async let ml: MondayLevelsPayload? = try? await MonitorAPI.shared.get(
                "/api/monday-fib/levels",
                query: [URLQueryItem(name: "symbol", value: target)]
            )
            async let mol: MonthLevelsPayload? = try? await MonitorAPI.shared.get(
                "/api/month-first-week-1618/levels",
                query: [URLQueryItem(name: "symbol", value: target)]
            )
            async let tl: TrendlineLinePayload? = try? await MonitorAPI.shared.get(
                "/api/trendline-line",
                query: [URLQueryItem(name: "symbol", value: target)]
            )
            let nowMs = Int64(Date().timeIntervalSince1970 * 1000)
            let fromMs = nowMs - Int64(90 * 86_400 * 1000)
            async let histWk: MondayWeeklyLevelsPayload? = try? await MonitorAPI.shared.get(
                "/api/monday-fib/weekly-levels",
                query: [
                    URLQueryItem(name: "symbol", value: target),
                    URLQueryItem(name: "from_ms", value: String(fromMs)),
                    URLQueryItem(name: "to_ms", value: String(nowMs)),
                ]
            )

            let (mRes, moRes, tlRes, wkRes) = await (ml, mol, tl, histWk)
            guard !Task.isCancelled, let self, self.symbol == target else { return }
            if let mRes { self.mondayLevels = mRes }
            if let moRes { self.monthRanges = moRes.ranges }
            self.backendTrendline = tlRes?.line
            self.trendlineStatus = tlRes?.status
            self.trendlineReason = tlRes?.reason
            if let wkRes { self.historicalMondays = wkRes.weeks }
            self.recomputeIndicators()

            // Auto-retry `/api/trendline-line` if backend is mid hourly rescan (`stale_scan`)
            if tlRes?.status == "unavailable" {
                for _ in 0..<15 {
                    try? await Task.sleep(for: .seconds(8))
                    guard !Task.isCancelled, self.symbol == target else { return }
                    if let retry: TrendlineLinePayload = try? await MonitorAPI.shared.get(
                        "/api/trendline-line",
                        query: [URLQueryItem(name: "symbol", value: target)]
                    ), self.symbol == target {
                        self.backendTrendline = retry.line
                        self.trendlineStatus = retry.status
                        self.trendlineReason = retry.reason
                        if retry.status == "ready" { break }
                    }
                }
            }
        }
    }

    func ensureH4Covers(timeSeconds: Double) {
        guard !h4ReachedOldest, !h4ExtendingOlder,
              let oldest = h4TrendCandles.first?.time else { return }
        let needed = timeSeconds - 90 * 86_400 // keep 90-day 4H warmup before left viewport edge
        guard needed < oldest else { return }
        h4ExtendingOlder = true
        let target = symbol
        let endMs = Int64(oldest * 1000.0)
        let startMs = Int64(max(0, needed - 180 * 86_400) * 1000.0)
        Task { [weak self] in
            let older = await MonitorAPI.shared.fetchOkxHistoricalCandles(
                instId: target,
                period: .h4,
                startMs: startMs,
                endMs: endMs,
                maxPages: 8
            )
            guard let self else { return }
            self.h4ExtendingOlder = false
            guard self.symbol == target else { return }
            var byTime: [Double: Candle] = [:]
            for c in self.h4TrendCandles { byTime[c.time] = c }
            let before = byTime.count
            for c in older { byTime[c.time] = c }
            if byTime.count == before {
                self.h4ReachedOldest = true
            } else {
                self.h4TrendCandles = byTime.values.sorted { $0.time < $1.time }
                self.recomputeIndicators()
            }
        }
    }

    func refreshTrendlineOnly() {
        let target = symbol
        Task { [weak self] in
            if let res: TrendlineLinePayload = try? await MonitorAPI.shared.get(
                "/api/trendline-line",
                query: [URLQueryItem(name: "symbol", value: target)]
            ) {
                guard let self, self.symbol == target else { return }
                self.backendTrendline = res.line
                self.trendlineStatus = res.status
                self.trendlineReason = res.reason
            }
        }
    }
}

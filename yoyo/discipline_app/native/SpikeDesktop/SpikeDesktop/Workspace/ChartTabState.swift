import AppKit
import Foundation
import SwiftUI


@MainActor @Observable
final class ChartTabState: Identifiable {
    let id: UUID
    private(set) var isActive = false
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
    @ObservationIgnored var historyPageTask: Task<Void, Never>?
    @ObservationIgnored var historyRetryAfter = Date.distantPast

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
    var playbookModelsV3: PlaybookModelV3Snapshot = .empty
    private(set) var playbookModelsV4: PlaybookModelV3Snapshot = .empty
    private(set) var playbookModelsV7: PlaybookV7Snapshot = .empty
    var activePlaybookSnapshot: PlaybookModelV3Snapshot {
        if overlayConfig.showPlaybookModelsV6 {
            guard replayPayload == nil else { return .empty }
            return PlaybookModelV6Engine.preview(
                calendar: playbookModelsV3.liveRadar, structure: playbookModelsV4.liveRadar,
                symbol: symbol, period: effectivePeriod, bars: visibleCandles,
                cutoff: barReplayCutoffTime ?? Date().timeIntervalSince1970
            )
        }
        return overlayConfig.showPlaybookModelsV4 ? playbookModelsV4 : playbookModelsV3
    }

    // Compare auxiliary data as well as the exact closed primary bars before reusing a V4 result.
    private struct StructureContext: Equatable {
        let pinnedID: String?
        let settings: PlaybookV3Settings
        let trendlines: [V19TrendlineRec]
        let quarterHours: [Candle]
        let benchmark: [Candle]
    }
    @ObservationIgnored private var lastStructureContext: StructureContext?
    var momentumV1: MomentumV1Snapshot = .empty
    var spikeBurstV1: SpikeBurstV1Snapshot = .empty
    var spikeBurstV9: SpikeBurstV9Snapshot = .empty
    var spikeBurstV131: SpikeBurstV131Snapshot = .empty
    var fanshenV1: FanshenV1Snapshot = .empty
    var stochastic: StochasticSnapshot = .empty
    /// Cached merged month-first-week ranges so 120Hz canvas frames never re-scan thousands of bars with Calendar.
    var cachedMergedMonthRanges: [MonthFirstWeekRange] = []
    private(set) var structureRanges: [StructureRange] = []
    @ObservationIgnored private var lastStructureInput: (key: String, chart: CandlePeriod, closed: [Candle], reference: [Candle])?
    @ObservationIgnored private var structureHours: (source: String, bars: [Candle])?
    @ObservationIgnored private var structureHourTask: Task<Void, Never>?
    @ObservationIgnored private var structureHourRequest: String?

    var structurePeriod: CandlePeriod {
        indicatorSettings.structureRange.rangePeriod(for: effectivePeriod)
    }

    private var structureSource: String {
        guard let replayPayload else { return "OKX|\(symbol)" }
        return "replay-\(replayPayload.source ?? replayPayload.track)|\(replayPayload.symbol)"
    }

    private var structureKey: String {
        let settings = indicatorSettings.structureRange
        let anchor = settings.useLastTest ? "test" : "extreme"
        return "\(settings.confirmationMode.rawValue)|\(structureSource)|\(structurePeriod.rawValue)|\(anchor)"
    }

    var pinnedStructureID: String? {
        get { overlayConfig.structurePins?[structureKey] }
        set {
            var pins = overlayConfig.structurePins ?? [:]
            pins[structureKey] = newValue
            overlayConfig.structurePins = pins.isEmpty ? nil : pins
            if let input = lastStructureInput, input.key == structureKey, input.chart == effectivePeriod, overlayConfig.needsStructureRadar {
                updateStructureModel(closed: input.closed, trendlines: lastStructureContext?.trendlines ?? [])
            }
        }
    }

    var displayedStructureRanges: [StructureRange] {
        guard overlayConfig.needsStructureRadar else { return [] }
        guard let id = pinnedStructureID else { return structureRanges }
        // A pinned range must disappear when rewinding before its confirmation.
        guard let pinned = structureRanges.last(where: { $0.id == id }) else { return [] }
        return [pinned]
    }

    var indicatorSettings: IndicatorSettings = .default
    /// Full native 4H history (multi-year progressive fetch) for 1:1 V1.9 4H Main Trendline V1.3 across ALL history.
    var h4TrendCandles: [Candle] = []
    private var h4ReachedOldest = false
    private var h4ExtendingOlder = false
    /// On-demand auxiliary 5m & 1H bars for multi-TF indicators (V13.1 / V3 fallback).
    var auxM5Candles: [Candle] = []
    var auxH1Candles: [Candle] = []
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
    /// Long-horizon BTC-USDT-SWAP 4H benchmark (2+ years, auto-extended when scrolling deep history) for V7 TL4H-L3.
    var btcBenchmarkH4: [Candle] = []
    private var btcH4ExtendTask: Task<Void, Never>?
    private var btcH4ExtendFloor: Double = .infinity
    var cachedCloudSignals: [CloudSignalItem] = []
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
        replayPayload?.candles ?? barReplaySourceCandles ?? controller.historyWindow?.bars ?? repo.candles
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
        isActive = true
        if !(barReplayActive && !barReplayPicking && barReplaySourceCandles != nil) {
            if repo.activeSymbol == symbol && repo.activePeriod == period {
                repo.resume()
            } else {
                repo.switchTo(symbol: symbol, period: period, startStreaming: true)
            }
        }
        if contextSymbol != symbol {
            loadSymbolContext(force: true)
        }
        recomputeIndicators()
    }

    func deactivate() {
        guard isActive else { return }
        isActive = false
        historyPageTask?.cancel()
        historyPageTask = nil
        cancelStructureHours()
        lastStructureInput = nil
        repo.pause()
    }

    func setSymbol(
        _ next: String,
        period nextPeriod: CandlePeriod? = nil,
        focusTime: Double? = nil
    ) {
        let normalized = next.isEmpty ? "ETH-USDT-SWAP" : next
        let p = nextPeriod ?? period
        let symbolChanged = (normalized != symbol)
        let periodChanged = (p != period)
        if !symbolChanged, periodChanged, focusTime == nil, replayPayload == nil, !barReplayActive {
            setPeriod(p)
            return
        }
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

        clearStructureModel()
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
                repo.switchTo(symbol: normalized, period: p, startStreaming: isActive)
                if symbolChanged {
                    loadSymbolContext(force: true)
                }
                controller.markNeedsResetToLatest()
                recomputeIndicators()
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
                    preserveExactCursor: true
                )
            }
            return
        }

        repo.switchTo(symbol: normalized, period: p, startStreaming: isActive)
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
    func setPeriod(_ nextPeriod: CandlePeriod) {
        if let replay = replayPayload {
            let preserveCursor = (barReplayActive && !barReplayPicking && barReplayIndex < replay.candles.count - 1) ? barReplayCursorTime : nil
            loadReplay(track: replay.track, tradeId: replay.tradeId, period: nextPeriod, preserveCursorTime: preserveCursor)
            return
        }
        guard nextPeriod != period else { return }
        clearStructureModel()

        if barReplayActive {
            stopBarReplayPlayback()
            barReplayFetchTask?.cancel()
            period = nextPeriod

            if barReplayPicking {
                barReplaySourceCandles = nil
                controller.markNeedsResetToLatest()
                repo.switchTo(symbol: symbol, period: nextPeriod, startStreaming: isActive)
                recomputeIndicators()
                return
            }

            let targetCursor = barReplayCursorTime ?? visibleCandles.last.map { $0.time + period.seconds }
            if let cursor = targetCursor {
                barReplayCursorTime = cursor
                loadFreeReplayWindow(aroundCursorTime: cursor, targetPeriod: nextPeriod)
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
        controller.prepareForPeriodChange(bars: sourceCandles, period: period)
        period = nextPeriod
        repo.switchTo(symbol: symbol, period: nextPeriod, startStreaming: isActive)
        recomputeIndicators()
    }

    func loadReplay(
        track: String,
        tradeId: Int,
        period replayPeriod: CandlePeriod,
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

                self.controller.historyWindow = nil
                self.controller.clearPeriodAnchor()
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

    func toggleFreeBarReplay() {
        if barReplayActive && replayPayload == nil {
            exitBarReplay()
        } else {
            barReplayActive = true
            beginBarReplayPick()
        }
    }

    func beginBarReplayPick() {
        if let window = controller.historyWindow {
            barReplaySourceCandles = window.bars
            controller.historyWindow = nil
        }
        controller.clearPeriodAnchor()
        stopBarReplayPlayback()
        barReplayActive = true
        barReplayPicking = true
        barReplayNoDataMessage = nil
        if replayPayload == nil && (barReplaySourceCandles?.isEmpty == true || repo.activeSymbol != symbol || repo.activePeriod != period) {
            barReplaySourceCandles = nil
            repo.switchTo(symbol: symbol, period: period, startStreaming: isActive)
        }
        recomputeIndicators()
    }

    func commitBarReplayCut(at index: Int) {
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

    func pickEarliestReplayBar() {
        if replayPayload != nil {
            let src = sourceCandles
            guard !src.isEmpty else { return }
            commitBarReplayCut(at: min(20, max(0, src.count - 1)))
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
                    self.commitBarReplayCut(at: min(20, max(0, src.count - 1)))
                }
                return
            }
            guard !Task.isCancelled, self.barReplayActive else { return }
            let startCursorSec = earliestMs / 1000.0 + p.seconds * 24.0
            self.barReplayCursorTime = startCursorSec
            self.loadFreeReplayWindow(aroundCursorTime: startCursorSec, targetPeriod: p)
        }
    }

    func pickRandomReplayBar() {
        if replayPayload != nil {
            let total = sourceCandles.count
            guard total > 10 else { return }
            let lo = max(15, Int(Double(total) * 0.2))
            let hi = max(lo, Int(Double(total) * 0.8))
            commitBarReplayCut(at: Int.random(in: lo...hi))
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
            self.loadFreeReplayWindow(aroundCursorTime: randomCursor, targetPeriod: p)
        }
    }

    /// Jumps replay to any user-selected calendar date/time; uses local SSD full-history first, then OKX historical fallback.
    func pickReplayDate(_ date: Date) {
        let target = min(date.timeIntervalSince1970, Date().timeIntervalSince1970)
        if replayPayload != nil {
            let src = sourceCandles
            guard !src.isEmpty else { return }
            let idx = Self.indexAtOrBefore(cursorCloseTime: target + effectivePeriod.seconds, in: src, periodSeconds: effectivePeriod.seconds)
            commitBarReplayCut(at: idx)
            return
        }

        let p = period
        let cur = sourceCandles
        if let first = cur.first?.time, let last = cur.last?.time,
           target >= first + p.seconds * 35 && target <= last + p.seconds {
            let idx = Self.indexAtOrBefore(cursorCloseTime: target + p.seconds, in: cur, periodSeconds: p.seconds)
            commitBarReplayCut(at: idx)
        } else {
            barReplayActive = true
            barReplayPicking = false
            barReplayCursorTime = target + p.seconds
            loadFreeReplayWindow(aroundCursorTime: target + p.seconds, targetPeriod: p)
        }
    }

    /// Unified leftward pagination entry point for normal charts, scissor-pick mode, AND active historical slice replay.
    func loadOlderHistoryForCurrentView() {
        if controller.historyWindow != nil {
            extendHistoryWindowIfNeeded()
        } else if barReplayActive && barReplaySourceCandles != nil {
            extendFreeReplayBackwardIfNeeded()
        } else {
            if !barReplayActive, let oldest = repo.candles.first?.time,
               controller.requestPeriodHistoryIfNeeded(earliest: oldest, request: { repo.ensureCovers(timeSeconds: $0) }) {
                return
            }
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
            }
        }
    }

    /// Seamlessly prepends older historical pages when the user pans left during Bar Replay (zero cut-point shift!).
    private func extendFreeReplayBackwardIfNeeded() {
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

    func ensureHistoricalMondaysCover(aroundSec: Double) {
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
    func startStrategyTradeAutoPlay() {
        guard let replay = replayPayload else { return }
        let src = replay.candles
        guard !src.isEmpty else { return }
        let entrySec = (replay.backtestTrade.entryStartMs ?? replay.backtestTrade.entryMs) / 1000.0
        var entryIdx = src.firstIndex(where: { $0.time >= entrySec }) ?? max(0, src.count / 2)
        entryIdx = max(0, min(entryIdx, src.count - 1))
        let startIdx = max(min(20, entryIdx), entryIdx - 24)
        commitBarReplayCut(at: startIdx)
        startBarReplayPlayback()
    }

    func toggleBarReplayPlay() {
        if barReplayPlaying {
            stopBarReplayPlayback()
        } else {
            let total = sourceCandles.count
            guard total > 1 else { return }
            if barReplayPicking {
                if replayPayload != nil {
                    startStrategyTradeAutoPlay()
                    return
                }
                commitBarReplayCut(at: max(15, Int(Double(total) * 0.65)))
            } else if barReplayIndex >= total - 1 {
                if replayPayload != nil {
                    startStrategyTradeAutoPlay()
                    return
                }
                commitBarReplayCut(at: min(30, total - 1))
            }
            startBarReplayPlayback()
        }
    }

    /// TradingView-exact replay viewport preservation:
    /// - NEVER snaps or resets user's pan/zoom layout when a new bar plays!
    /// - If user scrolled away to inspect history (`offset < 0`) OR has generous blank space on the right (`offset > 5`),
    ///   keep the visible canvas pinned motionless so new bars naturally grow rightward.
    /// - Only gently pans 1 bar left once the latest replayed bar approaches the right price-axis margin (`0 <= offset <= 5`).
    private func advanceReplayBar(to nextIndex: Int) {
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
        extendFreeReplayForwardIfNeeded()
    }

    func stepBarReplay(by delta: Int) {
        let total = sourceCandles.count
        guard total > 0, !barReplayPicking else { return }
        stopBarReplayPlayback()
        let next = max(0, min(total - 1, barReplayIndex + delta))
        advanceReplayBar(to: next)
    }

    func jumpBarReplayToEnd() {
        stopBarReplayPlayback()
        barReplayPicking = false
        barReplayNoDataMessage = nil
        if replayPayload == nil && (barReplaySourceCandles != nil || repo.activeSymbol != symbol || repo.activePeriod != period) {
            // Restore live candles when jumping to real-time end
            barReplaySourceCandles = nil
            repo.switchTo(symbol: symbol, period: period, startStreaming: isActive)
        }
        let src = sourceCandles
        barReplayIndex = max(0, src.count - 1)
        barReplayCursorTime = src.last.map { $0.time + effectivePeriod.seconds }
        recomputeIndicators()
        controller.jumpToLatestKeepingSpacing()
    }

    func exitBarReplay() {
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
            repo.switchTo(symbol: symbol, period: period, startStreaming: isActive)
        }
        recomputeIndicators()
    }

    private func startBarReplayPlayback() {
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
                self.advanceReplayBar(to: self.barReplayIndex + 1)
            }
        }
    }

    private func stopBarReplayPlayback() {
        barReplayTask?.cancel()
        barReplayTask = nil
        barReplayPlaying = false
    }

    private func clearStructureModel() {
        cancelStructureHours()
        lastStructureInput = nil
        lastStructureContext = nil
        if !structureRanges.isEmpty { structureRanges = [] }
        if playbookModelsV4 != .empty { playbookModelsV4 = .empty }
    }

    private func cancelStructureHours() {
        structureHourTask?.cancel()
        structureHourTask = nil
        structureHourRequest = nil
    }

    /// A cold 1m chart can cover less than a single swing. Load the same instrument's 1H
    /// history independently, without borrowing live OKX data for strategy replays.
    private func ensureStructureHours(through end: Double, from first: Double, reference: [Candle]) {
        guard isActive, replayPayload == nil, end > 0 else { return }
        let hour = CandlePeriod.h1.seconds
        let hasTail = reference.last?.time == end - hour
        let tail = CandleRepository.trailingContiguousSlice(from: reference, period: .h1)
        let hasHistory = tail.count >= 100 && (tail.first?.time ?? end) <= first
            && (structureHours?.bars.first?.time ?? end) <= first
        guard !hasTail || !hasHistory else { return }
        let target = symbol
        let count = min(2400, max(720, Int((end - first) / hour) + 240))
        let request = "\(target)|\(Int(end))|\(count / 240)"
        guard request != structureHourRequest else { return }
        cancelStructureHours()
        structureHourRequest = request
        let endMs = Int64(end * 1000)
        structureHourTask = Task { [weak self] in
            let local: FullHistoryCandlesPayload? = try? await MonitorAPI.shared.get(
                "/api/full-history/candles", query: [
                    URLQueryItem(name: "symbol", value: target),
                    URLQueryItem(name: "period", value: CandlePeriod.h1.rawValue),
                    URLQueryItem(name: "before_ms", value: String(endMs)),
                    URLQueryItem(name: "limit", value: String(count))
                ], timeout: 3)
            guard !Task.isCancelled else { return }
            var fetched = local?.source == "local_full_history" ? local?.candles ?? [] : []
            if fetched.last?.time != end - hour {
                fetched = await MonitorAPI.shared.fetchOkxHistoricalCandles(
                    instId: target, period: .h1,
                    startMs: endMs - Int64(count) * CandlePeriod.h1.ms,
                    endMs: endMs - CandlePeriod.h1.ms, maxPages: (count + 299) / 300)
            }
            guard !Task.isCancelled, let self, self.structureHourRequest == request,
                  self.isActive, self.symbol == target, self.replayPayload == nil,
                  (self.structurePeriod != self.effectivePeriod && self.overlayConfig.needsStructureRadar)
                    || (self.effectivePeriod.seconds < CandlePeriod.h1.seconds && self.overlayConfig.showPlaybookModelsV7),
                  !fetched.isEmpty else { return }
            self.structureHours = (self.structureSource, fetched)
            self.lastStructureInput = nil
            self.recomputeIndicators()
        }
    }

    func updateStructureRanges(bars: [Candle], now: Double, trendlines: [V19TrendlineRec] = []) {
        guard overlayConfig.needsStructureRadar else {
            clearStructureModel()
            return
        }
        let period = effectivePeriod
        let cutoff = min(barReplayCutoffTime ?? now, now)
        var end = bars.endIndex
        while end > 0, !bars[end - 1].confirmed || bars[end - 1].time + period.seconds > cutoff {
            end -= 1
        }
        let key = structureKey
        if let last = lastStructureInput, last.key == key, last.chart == period, last.closed.count == end,
           last.closed.elementsEqual(bars[..<end]) {
            updateStructureModel(closed: last.closed, trendlines: trendlines)
            return
        }
        let closed = Array(bars[..<end])
        let reference: [Candle]
        if structurePeriod != period, let first = closed.first, let last = closed.last {
            let hour = CandlePeriod.h1.seconds
            let through = floor((last.time + period.seconds) / hour) * hour
            if structureHours?.source != structureSource {
                let cached = isActive && replayPayload == nil ? repo.readDiskCache(symbol: symbol, period: .h1) : nil
                structureHours = (structureSource, cached ?? [])
            }
            let hours = StructureRangeEngine.hourlyBars(native: structureHours?.bars ?? [],
                chart: closed, period: period, cutoff: through)
            ensureStructureHours(through: through, from: first.time, reference: hours)
            // Never extend a stale range through missing hourly closes.
            reference = hours.last?.time == through - hour ? hours : []
        } else {
            cancelStructureHours()
            reference = closed
            if period == .h1, !closed.isEmpty { structureHours = (structureSource, closed) }
        }
        if lastStructureInput?.key != key || lastStructureInput?.reference != reference {
            let ranges = StructureRangeEngine.compute(
                candles: reference, period: structurePeriod, cutoffTime: cutoff,
                useLastTest: indicatorSettings.structureRange.useLastTest,
                confirmationMode: indicatorSettings.structureRange.confirmationMode
            )
            if ranges != structureRanges { structureRanges = ranges }
        }
        lastStructureInput = (key, period, closed, reference)
        lastStructureContext = nil
        updateStructureModel(closed: closed, trendlines: trendlines)
    }

    private func updateStructureModel(closed: [Candle], trendlines: [V19TrendlineRec]) {
        let period = effectivePeriod
        let useAux = replayPayload == nil
        let context = StructureContext(
            pinnedID: pinnedStructureID, settings: indicatorSettings.playbookV4,
            trendlines: useAux ? trendlines : [],
            quarterHours: useAux && needsStructureM15 ? auxCloudM15Candles : [],
            benchmark: useAux ? btcBenchmarkH1 : []
        )
        guard context != lastStructureContext else { return }
        lastStructureContext = context
        let snapshot = PlaybookModelV4Engine.compute(
            symbol: replayPayload?.symbol ?? symbol, period: period, candles: closed,
            ranges: displayedStructureRanges, m15Candles: context.quarterHours,
            trendlines: context.trendlines, btcH1Candles: context.benchmark,
            settings: context.settings, cutoffTime: (closed.last?.time ?? 0) + period.seconds,
            confirmationMode: indicatorSettings.structureRange.confirmationMode,
            rangePeriod: structurePeriod
        )
        if snapshot != playbookModelsV4 { playbookModelsV4 = snapshot }
    }

    private var needsStructureM15: Bool {
        overlayConfig.needsStructureRadar && structurePeriod == effectivePeriod && effectivePeriod != .m15 &&
            PlaybookV3RangeScope.structure.usesQuarterHourRetests(effectivePeriod)
    }

    func applyIndicatorSettings(_ settings: IndicatorSettings) {
        let old = indicatorSettings
        guard old != settings else { return }
        indicatorSettings = settings
        if isActive && overlayConfig.consumesChange(from: old, to: settings, period: effectivePeriod) {
            recomputeIndicators()
        }
    }

    func recomputeIndicators(cloudSignals: [CloudSignalItem]? = nil, settings: IndicatorSettings? = nil) {
        if let cloudSignals {
            cachedCloudSignals = cloudSignals
        }
        if let settings {
            indicatorSettings = settings
        }
        guard isActive else { return }
        let bars = visibleCandles
        let cfg = overlayConfig
        let next = ComputedIndicators.compute(
            candles: bars,
            period: effectivePeriod,
            needMA: cfg.showAverages,
            needCloud: cfg.showCloud || (cfg.isV7Active(inStrategyReplay: replayPayload != nil) && indicatorSettings.playbookV7.showCloudBand),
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
        if v19.fingerprint != cloudV19.fingerprint || v19.mondayWicks != cloudV19.mondayWicks {
            cloudV19 = v19
        }

        if needsStructureM15 && replayPayload == nil && auxCloudM15Candles.isEmpty {
            ensurePlaybookV3AuxM15IfNeeded()
        }
        updateStructureRanges(bars: bars, now: Date().timeIntervalSince1970, trendlines: v19.trendlines)

        // Month-first-week overlay is retired by owner; keep empty array with zero CPU work.
        if !cachedMergedMonthRanges.isEmpty {
            cachedMergedMonthRanges = []
        }

        let nowSecForPm = Date().timeIntervalSince1970

        // 1) Independent V3.0 Playbook Model Annotations (Causal 2/2 Swing MSB + Outer SD + 30% 15m Deep Reject + Multi-TF)
        if cfg.needsCalendarRadar && replayPayload == nil {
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

            let preview = cfg.showPlaybookModelsV6
            let closedThrough = min(barReplayCutoffTime ?? nowSecForPm, nowSecForPm)
            let quarterBars = effectivePeriod == .m15 ? bars : auxCloudM15Candles
            let pm3 = PlaybookModelV3Engine.compute(
                symbol: symbol,
                chartPeriod: effectivePeriod,
                evalCandles: preview ? evalBarsV3.filter(\.confirmed) : evalBarsV3,
                evalPeriod: evalPeriodV3,
                m15Candles: preview ? quarterBars.filter { $0.confirmed && $0.time + 900 <= closedThrough } : quarterBars,
                weeks: v19.weeks,
                monthRanges: cachedMergedMonthRanges.isEmpty ? effectiveMonthRanges : cachedMergedMonthRanges,
                trendlines: v19.trendlines,
                btcH1Candles: preview ? btcBenchmarkH1.filter { $0.confirmed && $0.time + 3600 <= closedThrough } : btcBenchmarkH1,
                settings: indicatorSettings.playbookV3,
                isLastEvalBarLive: !preview && lastV3Live,
                cutoffTime: preview ? closedThrough : barReplayCutoffTime
            )
            if pm3 != playbookModelsV3 {
                playbookModelsV3 = pm3
            }
        } else if !playbookModelsV3.fingerprint.isEmpty {
            playbookModelsV3 = .empty
        }

        // 4) Independent V7.0 All-in-One Engine (Structure + Macro Anchor + Full Symmetric M1-M4)
        updatePlaybookV7(
            bars: bars,
            now: nowSecForPm,
            v19: v19,
            monthRanges: cachedMergedMonthRanges.isEmpty ? effectiveMonthRanges : cachedMergedMonthRanges,
            cloudSegments: next.cloudSegments
        )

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

    /// Lightweight on-demand 1H history fetch for SPIKE Model Annotations V3.0 ultra-fine fallback.
    func ensurePlaybookAuxH1IfNeeded(force: Bool = false) {
        let needForAny = overlayConfig.needsCalendarRadar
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

    private var needsV7M15: Bool {
        overlayConfig.showPlaybookModelsV7 && replayPayload == nil && effectivePeriod != .m15 &&
            effectivePeriod.seconds >= 900 && effectivePeriod.seconds <= 14400
    }

    func updatePlaybookV7(
        bars: [Candle],
        now: Double,
        v19: SpikeCloudV19Snapshot,
        monthRanges: [MonthFirstWeekRange],
        cloudSegments: [CloudBandSegment]
    ) {
        guard overlayConfig.isV7Active(inStrategyReplay: replayPayload != nil) else {
            if !playbookModelsV7.fingerprint.isEmpty { playbookModelsV7 = .empty }
            return
        }
        let v7Settings = indicatorSettings.playbookV7
        let period = effectivePeriod
        let cutoff = min(barReplayCutoffTime ?? now, now)
        if needsV7M15 && auxCloudM15Candles.isEmpty {
            ensurePlaybookV3AuxM15IfNeeded()
        }
        let closed = bars.filter { $0.isValid && $0.confirmed && $0.time + period.seconds <= cutoff }
            .sorted { $0.time < $1.time }
        let v7RangePeriod = v7Settings.rangePeriod(for: period)
        var causalH1Bars: [Candle] = []
        if period.seconds < CandlePeriod.h1.seconds, let first = closed.first, let last = closed.last {
            let hour = CandlePeriod.h1.seconds
            let through = floor((last.time + period.seconds) / hour) * hour
            if structureHours?.source != structureSource {
                let cached = isActive ? repo.readDiskCache(symbol: symbol, period: .h1) : nil
                structureHours = (structureSource, cached ?? [])
            }
            let hours = StructureRangeEngine.hourlyBars(
                native: structureHours?.bars ?? [],
                chart: closed,
                period: period,
                cutoff: through
            )
            ensureStructureHours(through: through, from: first.time, reference: hours)
            causalH1Bars = hours.last?.time == through - hour ? hours : []
        } else if period == .h1 {
            causalH1Bars = closed
        }

        let referenceBars: [Candle] = (v7RangePeriod != period) ? causalH1Bars : closed
        let v7Ranges = PlaybookV7RangeEngine.compute(
            candles: referenceBars,
            period: v7RangePeriod,
            cutoffTime: cutoff,
            settings: v7Settings
        )

        // For lower timeframes (< 1H), always compute causal 1H SwingBox ranges as HTF anchor levels for HTF-Sniper & LTF overlay.
        let htfRanges: [PlaybookV7Range] = {
            guard period.seconds < CandlePeriod.h1.seconds, !causalH1Bars.isEmpty else { return [] }
            if v7RangePeriod == .h1 { return v7Ranges }
            return PlaybookV7RangeEngine.computeSwingBox(
                candles: causalH1Bars,
                period: .h1,
                cutoffTime: cutoff,
                settings: v7Settings
            )
        }()

        // Always compute symmetric 4H resistance + support trendlines for V7 without mutating V1.9 preferences.
        var tlSettings = indicatorSettings.cloudV19
        tlSettings.tlShowSupport = true
        let v7Trendlines = SpikeCloudV19Engine.compute4HTrendlines(
            chartCandles: bars,
            chartPeriod: period,
            nativeH4Candles: h4TrendCandles,
            settings: tlSettings,
            cutoffTime: cutoff
        )

        let m15Source = effectivePeriod == .m15 ? closed : auxCloudM15Candles
        let btcH1Source: [Candle] = {
            if PlaybookModelV3Engine.normalizedBase(symbol) == "BTC" {
                return causalH1Bars.isEmpty ? btcBenchmarkH1 : causalH1Bars
            }
            return btcBenchmarkH1
        }()
        if period.seconds >= CandlePeriod.m30.seconds, period.seconds <= CandlePeriod.h4.seconds,
           let earliestBar = closed.first?.time {
            ensureBtcBenchmarkH4Covers(earliest: earliestBar)
        }
        let btcH4Source: [Candle] = {
            if PlaybookModelV3Engine.normalizedBase(symbol) == "BTC" {
                if effectivePeriod == .h4 { return closed }
                if !h4TrendCandles.isEmpty { return h4TrendCandles }
            }
            return btcBenchmarkH4
        }()
        let snap = PlaybookV7ModelEngine.compute(
            symbol: symbol,
            period: period,
            candles: closed,
            ranges: v7Ranges,
            h1Candles: causalH1Bars,
            htfRanges: htfRanges,
            m15Candles: m15Source,
            weeks: v19.weeks,
            mondayWicks: v19.mondayWicks,
            monthRanges: monthRanges,
            trendlines: v7Trendlines,
            btcH1Candles: btcH1Source,
            btcH4Candles: btcH4Source,
            cloudSegments: cloudSegments,
            settings: v7Settings,
            cutoffTime: cutoff
        )
        if snap != playbookModelsV7 {
            playbookModelsV7 = snap
        }
    }

    func mergeBtcBenchmarkH4(_ incoming: [Candle]) {
        guard !incoming.isEmpty else { return }
        var byTime: [Double: Candle] = [:]
        for c in btcBenchmarkH4 { byTime[c.time] = c }
        for c in incoming where c.isValid && c.close > 0 { byTime[c.time] = c }
        btcBenchmarkH4 = byTime.values.sorted { $0.time < $1.time }
    }

    /// Ensures BTC 4H benchmark covers at least 20 days prior to the earliest visible chart candle
    /// so historical TL4H-L3 signals remain accurate even when scrolling 1-2+ years back.
    private func ensureBtcBenchmarkH4Covers(earliest: Double) {
        guard isActive, replayPayload == nil, earliest > 0 else { return }
        if btcBenchmarkH4.isEmpty,
           let cached = repo.readDiskCache(symbol: "BTC-USDT-SWAP", period: .h4),
           !cached.isEmpty {
            mergeBtcBenchmarkH4(cached)
        }
        let targetStart = earliest - 20.0 * 86_400.0
        let currentOldest = btcBenchmarkH4.first?.time ?? .infinity
        guard currentOldest > targetStart + 86_400.0 else { return }
        guard targetStart < btcH4ExtendFloor - 7.0 * 86_400.0 else { return }
        btcH4ExtendFloor = targetStart
        btcH4ExtendTask?.cancel()
        let endSec = min(Date().timeIntervalSince1970, currentOldest.isFinite ? (currentOldest + 4 * 14_400.0) : Date().timeIntervalSince1970)
        let startMs = Int64(targetStart * 1000.0)
        let endMs = Int64(endSec * 1000.0)
        btcH4ExtendTask = Task { [weak self] in
            let fetched = await MonitorAPI.shared.fetchOkxHistoricalCandles(
                instId: "BTC-USDT-SWAP", period: .h4, startMs: startMs, endMs: endMs, maxPages: 16
            )
            guard !Task.isCancelled, !fetched.isEmpty else { return }
            await MainActor.run {
                guard let self else { return }
                self.mergeBtcBenchmarkH4(fetched)
                if self.overlayConfig.showPlaybookModelsV7 {
                    self.recomputeIndicators()
                }
            }
        }
    }

    /// Lightweight on-demand 15m history fetch for SPIKE Model Annotations V3.0 so 1H/30m charts pin exact 15m deep-rejection markers.
    func ensurePlaybookV3AuxM15IfNeeded(force: Bool = false) {
        let needsV3 = overlayConfig.needsCalendarRadar && effectivePeriod != .m15 &&
            PlaybookModelV3Engine.rangeScope(for: effectivePeriod) == .weeklyMonday
        guard needsV3 || (needsStructureM15 && replayPayload == nil) || needsV7M15 else { return }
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

            let (mRes, tlRes, wkRes) = await (ml, tl, histWk)
            guard !Task.isCancelled, let self, self.symbol == target else { return }
            if let mRes { self.mondayLevels = mRes }
            self.monthRanges = []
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

extension ChartOverlayConfig {
    /// Hidden overlays still receive the settings, and compute on activation or when enabled.
    func consumesChange(from old: IndicatorSettings, to new: IndicatorSettings, period: CandlePeriod) -> Bool {
        if old.cloudV19 != new.cloudV19 { return true }
        return (needsStructureRadar && (old.structureRange.useLastTest != new.structureRange.useLastTest
                || old.structureRange.fixedH1OnLowerPeriods != new.structureRange.fixedH1OnLowerPeriods
                || old.structureRange.confirmationMode != new.structureRange.confirmationMode
                || old.playbookV4 != new.playbookV4))
            || (showAverages && old.dualMA != new.dualMA)
            || (needsCalendarRadar && old.playbookV3 != new.playbookV3)
            || (showPlaybookModelsV7 && old.playbookV7 != new.playbookV7)
            || (showMomentumV1 && old.momentumV1 != new.momentumV1)
            || (showSpikeBurstV1 && old.spikeBurstV1 != new.spikeBurstV1)
            || (showSpikeBurstV9 && old.spikeBurstV9 != new.spikeBurstV9)
            || (showSpikeBurstV131 && old.spikeBurstV131 != new.spikeBurstV131)
            || (showFanshenV1 && old.fanshenV1 != new.fanshenV1)
            || (showStochastic && old.stochastic != new.stochastic)
    }
}

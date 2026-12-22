import Foundation

/// SPIKE V7.0 All-in-One Strictly Causal Model Recognition Engine:
/// - 100% history/live parity (zero retrospective M3 outcome filtering, rolling causal M4 scan)
/// - Full long/short symmetric taxonomy: M1-A/B/C/D, M2-A/B/C/D, M3-A/B, M4-A/B/C/D
/// - Preserves confirmation sweeps, filters slow outside acceptance (`SlowOut`),
///   uses 15m early micro-MSB when 1H MSB is stale or past midpoint
/// - Real Order Block zones + separated Pre-Sweep (magnet) & Displacement (retest) FVGs
/// - Symmetric ±1.618 post-break recovery on Main ranges only, gated on quietWatch vs watching
/// - Dual Geometry (0..60) + Environment Resonance (0..40) scoring fusing Structure x NY Monday
enum PlaybookV7ModelEngine {
    private struct EvalWindow {
        let range: PlaybookV7Range
        let startTime: Double
        let endTime: Double
        let isRecovery: Bool
        let recoveryIsLong: Bool
    }

    private struct MacroAnchor {
        let label: String
        let high: Double
        let low: Double
        let mid: Double
        let upper1618: Double
        let lower1618: Double
    }

    // MARK: - Public Entry Point

    static func compute(
        symbol: String,
        period: CandlePeriod,
        candles: [Candle],
        ranges: [PlaybookV7Range],
        h1Candles: [Candle] = [],
        htfRanges: [PlaybookV7Range] = [],
        m15Candles: [Candle] = [],
        weeks: [V19WeekRange] = [],
        mondayWicks: [String: MondayWickTimes] = [:],
        monthRanges: [MonthFirstWeekRange] = [],
        trendlines: [V19TrendlineRec] = [],
        btcH1Candles: [Candle] = [],
        btcH4Candles: [Candle] = [],
        cloudSegments: [CloudBandSegment] = [],
        settings: PlaybookV7Settings = .default,
        cutoffTime: Double
    ) -> PlaybookV7Snapshot {
        let step = period.seconds
        let closed = candles
            .filter { $0.isValid && $0.confirmed && $0.time + step <= cutoffTime + 1.0 }
            .sorted { $0.time < $1.time }
        guard closed.count >= 12, let lastClosed = closed.last else {
            return PlaybookV7Snapshot(
                fingerprint: "v7|\(symbol)|\(period.rawValue)|empty|\(Int64(cutoffTime))",
                timeframeLabel: period.label,
                ranges: ranges,
                htfRanges: htfRanges,
                annotations: [],
                trendlines: trendlines,
                weeks: weeks,
                mondayWicks: mondayWicks,
                cloudSegments: cloudSegments,
                liveRadar: nil
            )
        }
        let end = lastClosed.time + step
        let m15Closed = ((period == .m15) ? closed : m15Candles)
            .filter { $0.isValid && $0.confirmed && $0.time + 900.0 <= end + 1.0 }
            .sorted { $0.time < $1.time }
        let isBTC = PlaybookModelV3Engine.normalizedBase(symbol) == "BTC"
        // Keep full closed BTC 1H series even when viewing BTC so BTC 4H green cloud works for TL4H-L3 on BTC too.
        let btcH1All = (isBTC && btcH1Candles.isEmpty && period == .h1 ? closed : btcH1Candles)
            .filter { $0.isValid && $0.confirmed && $0.time + 3600.0 <= end + 1.0 }
            .sorted { $0.time < $1.time }
        let btcH4All = (isBTC && btcH4Candles.isEmpty && period == .h4 ? closed : btcH4Candles)
            .filter { $0.isValid && $0.confirmed && $0.time + 14400.0 <= end + 1.0 }
            .sorted { $0.time < $1.time }
        let btcClosed = isBTC ? [] : btcH1All
        let causalTL = trendlines.filter { $0.bornTime <= end }

        // Resolve strictly causal 1H bars & 1H SwingBox ranges on lower timeframes (< 1H) even if caller omitted them.
        let resolvedH1Closed: [Candle] = {
            if period == .h1 { return closed }
            if period.seconds < CandlePeriod.h1.seconds {
                let raw = h1Candles.isEmpty
                    ? StructureRangeEngine.hourlyBars(native: [], chart: closed, period: period, cutoff: end)
                    : h1Candles
                return raw
                    .filter { $0.isValid && $0.confirmed && $0.time + 3600.0 <= end + 1.0 }
                    .sorted { $0.time < $1.time }
            }
            return []
        }()
        let resolvedHTFRanges: [PlaybookV7Range] = {
            guard period.seconds < CandlePeriod.h1.seconds else { return [] }
            if !htfRanges.isEmpty { return htfRanges }
            guard resolvedH1Closed.count >= 24 else { return [] }
            return PlaybookV7RangeEngine.computeSwingBox(
                candles: resolvedH1Closed, period: .h1, cutoffTime: end, settings: settings
            )
        }()

        let fp = [
            "v7", symbol, period.rawValue, "\(closed.count)", "\(Int64(lastClosed.time))",
            "r\(ranges.count)", ranges.last?.id ?? "", "hr\(resolvedHTFRanges.count)", "m15:\(m15Closed.count)",
            "w\(weeks.count)", "tl\(causalTL.count)", "btc\(btcH1All.count)", "btc4\(btcH4All.count)",
            settings.fingerprint, "\(Int64(cutoffTime))"
        ].joined(separator: "|")

        let (isSH, isSL) = PlaybookModelV3Engine.precomputeCausalSwings22(bars: closed, periodSeconds: step)
        let (m15SH, m15SL) = m15Closed.count >= 5
            ? PlaybookModelV3Engine.precomputeCausalSwings22(bars: m15Closed, periodSeconds: 900.0)
            : ([], [])
        let atrSeries = PlaybookV7RangeEngine.computeATR(closed)
        let (ema20, ema50) = computeEMA20_50(closed)
        let (btcEma20, btcEma50) = btcClosed.isEmpty ? ([], []) : computeEMA20_50(btcClosed)
        let btcIdxMap = Dictionary(
            btcClosed.enumerated().map { ($0.element.time, $0.offset) },
            uniquingKeysWith: { _, latest in latest }
        )

        let confirmedRanges = ranges.filter { $0.phase != .provisional && $0.readyTime <= end + 1.0 }
        let provisionalRange = ranges.last { $0.phase == .provisional }

        // Build primary windows + symmetric ±1.618 recovery windows on Main ranges only.
        var windows: [EvalWindow] = []
        for idx in confirmedRanges.indices {
            let box = confirmedRanges[idx]
            let nextReady = idx + 1 < confirmedRanges.count ? confirmedRanges[idx + 1].readyTime : Double.infinity
            let primaryEnd = min(box.invalidatedAt ?? Double.infinity, nextReady)
            windows.append(EvalWindow(
                range: box,
                startTime: box.readyTime,
                endTime: primaryEnd,
                isRecovery: false,
                recoveryIsLong: true
            ))

            if settings.enableSymmetricRecovery,
               box.tier == .main,
               let brokenAt = box.invalidatedAt,
               brokenAt < nextReady,
               brokenAt < end {
                if let rec = buildRecoveryWindow(
                    box: box,
                    brokenAt: brokenAt,
                    nextReady: nextReady,
                    bars: closed,
                    atrSeries: atrSeries,
                    step: step
                ) {
                    windows.append(rec)
                }
            }
        }

        var allAnnotations: [PlaybookV7Annotation] = []
        var liveCandidates: [(priority: Int, ann: PlaybookV7Annotation, radar: PlaybookV7LiveRadar)] = []

        for win in windows {
            let isLive = end < win.endTime - 1.0
            let (anns, liveRadar) = evaluateWindow(
                win: win,
                isLiveWindow: isLive,
                bars: closed,
                atrSeries: atrSeries,
                isSH: isSH,
                isSL: isSL,
                ema20: ema20,
                ema50: ema50,
                m15Closed: m15Closed,
                m15SH: m15SH,
                m15SL: m15SL,
                weeks: weeks,
                monthRanges: monthRanges,
                trendlines: causalTL,
                btcBars: btcClosed,
                btcIdxMap: btcIdxMap,
                btcEma20: btcEma20,
                btcEma50: btcEma50,
                isBTC: isBTC,
                period: period,
                settings: settings
            )
            allAnnotations.append(contentsOf: anns)
            if let liveRadar {
                liveCandidates.append(liveRadar)
            }
        }

        // --- Empirically Validated Box-Free Opportunity #1: TL4H-L3 (4H Res Trendline Break + 1H Green Cloud + BTC 4H Green Cloud) ---
        if settings.isEnabled(.tl4hBreak),
           period.seconds >= CandlePeriod.m30.seconds,
           period.seconds <= CandlePeriod.h4.seconds {
            let tl4hItems = evaluateTL4HL3(
                bars: closed,
                atrSeries: atrSeries,
                ema20: ema20,
                ema50: ema50,
                trendlines: causalTL,
                btcH1Bars: btcH1All,
                btcH4Bars: btcH4All,
                weeks: weeks,
                monthRanges: monthRanges,
                isBTC: isBTC,
                period: period,
                end: end
            )
            for item in tl4hItems {
                allAnnotations.append(item.ann)
                if let r = item.radar { liveCandidates.append((item.priority, item.ann, r)) }
            }
        }

        // --- Empirically Validated Box-Free Opportunity #2: Stretch-MR (1H Extreme EMA20 + RSI Mean Reversion) ---
        if settings.isEnabled(.stretchMR),
           period.seconds >= CandlePeriod.m30.seconds,
           period.seconds <= CandlePeriod.h4.seconds {
            let mrItems = evaluateStretchMR(
                bars: closed,
                atrSeries: atrSeries,
                ema20: ema20,
                btcH1Bars: btcH1All,
                btcH4Bars: btcH4All,
                isBTC: isBTC,
                period: period,
                end: end
            )
            for item in mrItems {
                allAnnotations.append(item.ann)
                if let r = item.radar { liveCandidates.append((item.priority, item.ann, r)) }
            }
        }

        // --- Empirically Validated LTF Opportunity #3: HTF-Sniper (1H Box / NY Monday + With 1H Cloud + 5m/15m Sweep-MSB) ---
        if settings.isEnabled(.htfSniper),
           period.seconds < CandlePeriod.h1.seconds {
            let sniperItems = evaluateHTFSniper(
                bars: closed,
                atrSeries: atrSeries,
                isSH: isSH,
                isSL: isSL,
                h1Closed: resolvedH1Closed,
                htfRanges: resolvedHTFRanges,
                weeks: weeks,
                isBTC: isBTC,
                period: period,
                end: end
            )
            for item in sniperItems {
                allAnnotations.append(item.ann)
                if let r = item.radar { liveCandidates.append((item.priority, item.ann, r)) }
            }
        }

        // Curated Edge mode: retain only the 4 empirically validated positive-edge setups (prune negative-edge noise by default).
        allAnnotations = allAnnotations.filter { ann in
            if !settings.showInvalidatedModels && ann.isInvalidated { return false }
            if settings.curatedEdgeOnly && !ann.isValidatedEdge { return false }
            return true
        }
        allAnnotations = deduplicateCrossFamily(allAnnotations, step: step)

        // Resolve top-right live radar.
        let filteredLive = settings.curatedEdgeOnly
            ? liveCandidates.filter { $0.ann.isValidatedEdge }
            : liveCandidates
        let chosenRadar: PlaybookV7LiveRadar? = {
            if let best = filteredLive
                .sorted(by: { lhs, rhs in
                    if lhs.priority != rhs.priority { return lhs.priority > rhs.priority }
                    return (lhs.ann.triggerTime ?? lhs.ann.originTime) > (rhs.ann.triggerTime ?? rhs.ann.originTime)
                }).first {
                return best.radar
            }
            return buildIdleRadar(
                latestConfirmed: confirmedRanges.last,
                provisional: provisionalRange,
                nowTime: lastClosed.time,
                nowClose: lastClosed.close,
                end: end,
                emaBull: ema20.last.flatMap { e20 in ema50.last.map { e20 >= $0 } } ?? true,
                period: period,
                weeks: weeks,
                monthRanges: monthRanges,
                isBTC: isBTC,
                settings: settings
            )
        }()

        return PlaybookV7Snapshot(
            fingerprint: fp,
            timeframeLabel: period.label,
            ranges: ranges,
            htfRanges: resolvedHTFRanges,
            annotations: allAnnotations,
            trendlines: causalTL,
            weeks: weeks,
            mondayWicks: mondayWicks,
            cloudSegments: cloudSegments,
            liveRadar: chosenRadar
        )
    }

    // MARK: - Symmetric Post-Break ±1.618 Recovery Window

    private static func buildRecoveryWindow(
        box: PlaybookV7Range,
        brokenAt: Double,
        nextReady: Double,
        bars: [Candle],
        atrSeries: [Double],
        step: Double
    ) -> EvalWindow? {
        let breakCloseIdx = PlaybookModelV3Engine.firstIndex(atOrAfter: brokenAt - step, in: bars)
        guard breakCloseIdx < bars.count, abs(bars[breakCloseIdx].time + step - brokenAt) <= step + 1.0 else {
            return nil
        }
        let brokeDown = bars[breakCloseIdx].close < box.low
        let brokeUp = bars[breakCloseIdx].close > box.high
        guard brokeDown != brokeUp else { return nil }

        var sweepStart: Double?
        var endTime = nextReady
        var outsideExtCount = 0

        for i in breakCloseIdx..<bars.count {
            let b = bars[i]
            let bClose = b.time + step
            if b.time >= nextReady { break }
            if i > breakCloseIdx && b.time - bars[i - 1].time != step {
                endTime = bars[i - 1].time + step
                break
            }
            let atr = max(atrSeries[i], 1e-9)
            if brokeDown {
                if sweepStart == nil {
                    if b.low < box.lower1618 {
                        sweepStart = b.time
                    } else if b.close >= box.low {
                        return nil
                    }
                }
                if b.close >= box.midpoint {
                    endTime = bClose
                    break
                }
                if b.close < box.lower1618 - 0.5 * atr {
                    outsideExtCount += 1
                    if outsideExtCount >= 2 {
                        endTime = bClose
                        break
                    }
                } else {
                    outsideExtCount = 0
                }
            } else {
                if sweepStart == nil {
                    if b.high > box.upper1618 {
                        sweepStart = b.time
                    } else if b.close <= box.high {
                        return nil
                    }
                }
                if b.close <= box.midpoint {
                    endTime = bClose
                    break
                }
                if b.close > box.upper1618 + 0.5 * atr {
                    outsideExtCount += 1
                    if outsideExtCount >= 2 {
                        endTime = bClose
                        break
                    }
                } else {
                    outsideExtCount = 0
                }
            }
        }
        guard let start = sweepStart, start < endTime else { return nil }
        return EvalWindow(
            range: box,
            startTime: start,
            endTime: endTime,
            isRecovery: true,
            recoveryIsLong: brokeDown
        )
    }

    // MARK: - Per-Window Evaluation

    private static func evaluateWindow(
        win: EvalWindow,
        isLiveWindow: Bool,
        bars: [Candle],
        atrSeries: [Double],
        isSH: [Bool],
        isSL: [Bool],
        ema20: [Double],
        ema50: [Double],
        m15Closed: [Candle],
        m15SH: [Bool],
        m15SL: [Bool],
        weeks: [V19WeekRange],
        monthRanges: [MonthFirstWeekRange],
        trendlines: [V19TrendlineRec],
        btcBars: [Candle],
        btcIdxMap: [Double: Int],
        btcEma20: [Double],
        btcEma50: [Double],
        isBTC: Bool,
        period: CandlePeriod,
        settings: PlaybookV7Settings
    ) -> ([PlaybookV7Annotation], (priority: Int, ann: PlaybookV7Annotation, radar: PlaybookV7LiveRadar)?) {
        let step = period.seconds
        let r0 = PlaybookModelV3Engine.firstIndex(atOrAfter: win.startTime, in: bars)
        guard r0 < bars.count, bars[r0].time < win.endTime else { return ([], nil) }
        var r1 = r0
        while r1 + 1 < bars.count && bars[r1 + 1].time < win.endTime { r1 += 1 }
        let rangeStartIdx = PlaybookModelV3Engine.firstIndex(atOrAfter: min(win.range.highTime, win.range.lowTime), in: bars)
        let minPivotIdx = max(2, rangeStartIdx)

        var emitted: [PlaybookV7Annotation] = []
        var livePick: (priority: Int, ann: PlaybookV7Annotation, radar: PlaybookV7LiveRadar)?

        func considerLive(_ prio: Int, _ ann: PlaybookV7Annotation, _ radar: PlaybookV7LiveRadar?) {
            guard isLiveWindow, let radar else { return }
            if livePick == nil || prio > livePick!.priority ||
                (prio == livePick!.priority && (ann.triggerTime ?? ann.originTime) > (livePick!.ann.triggerTime ?? livePick!.ann.originTime)) {
                livePick = (prio, ann, radar)
            }
        }

        // 1) M1 Family (M1-A/B/C/D) — runs on primary and recovery windows
        let m1Results = evaluateM1(
            win: win, r0: r0, r1: r1, minPivotIdx: minPivotIdx, isLive: isLiveWindow,
            bars: bars, atrSeries: atrSeries, isSH: isSH, isSL: isSL,
            ema20: ema20, ema50: ema50, m15Closed: m15Closed, m15SH: m15SH, m15SL: m15SL,
            weeks: weeks, monthRanges: monthRanges, trendlines: trendlines,
            btcBars: btcBars, btcIdxMap: btcIdxMap, btcEma20: btcEma20, btcEma50: btcEma50,
            isBTC: isBTC, period: period, settings: settings
        )
        for item in m1Results {
            emitted.append(item.ann)
            considerLive(item.priority, item.ann, item.radar)
        }

        // Recovery windows are dedicated to symmetric ±1.618 M1-C / M1-D only.
        if !win.isRecovery {
            // 2) M2 Family (4H Resistance + Support Trendline Break / Fakeout, ATR-normalized)
            let m2Results = evaluateM2(
                win: win, r0: r0, r1: r1, isLive: isLiveWindow,
                bars: bars, atrSeries: atrSeries, ema20: ema20, ema50: ema50,
                weeks: weeks, monthRanges: monthRanges, trendlines: trendlines,
                btcBars: btcBars, btcIdxMap: btcIdxMap, btcEma20: btcEma20, btcEma50: btcEma50,
                isBTC: isBTC, period: period, settings: settings
            )
            for item in m2Results {
                emitted.append(item.ann)
                considerLive(item.priority, item.ann, item.radar)
            }

            // 3) M3 Family (Zero retrospective filtering + Displacement + Hold vs Reclaim cut)
            let m3Results = evaluateM3(
                win: win, r0: r0, r1: r1, isLive: isLiveWindow,
                bars: bars, atrSeries: atrSeries, ema20: ema20, ema50: ema50,
                m15Closed: m15Closed, weeks: weeks, monthRanges: monthRanges,
                trendlines: trendlines, btcBars: btcBars, btcIdxMap: btcIdxMap,
                btcEma20: btcEma20, btcEma50: btcEma50, isBTC: isBTC, period: period, settings: settings
            )
            for item in m3Results {
                emitted.append(item.ann)
                considerLive(item.priority, item.ann, item.radar)
            }

            // 4) M4 Family (Rolling causal volatility-adaptive flush/squeeze + SMT + Leader Cloud)
            let m4Results = evaluateM4(
                win: win, r0: r0, r1: r1, isLive: isLiveWindow,
                bars: bars, atrSeries: atrSeries, isSH: isSH, isSL: isSL,
                ema20: ema20, ema50: ema50, weeks: weeks, monthRanges: monthRanges,
                trendlines: trendlines, btcBars: btcBars, btcIdxMap: btcIdxMap,
                btcEma20: btcEma20, btcEma50: btcEma50, isBTC: isBTC, period: period, settings: settings
            )
            for item in m4Results {
                emitted.append(item.ann)
                considerLive(item.priority, item.ann, item.radar)
            }
        }

        let deduped = deduplicateCrossFamily(emitted, step: step)
        return (deduped, livePick)
    }

    /// Cross-family structural winner-takes-all deduplication (strictly by causal hierarchy, never by unvalidated score).
    /// Hierarchy: M1 (400) > M4-A/C (300) > M2 (200) > M4-B/D (150) > M3 (100).
    /// - If M1 coincides with a same-direction M2 within 12 bars, fold TL4H confluence into the M1 label (`M1-B+TL`).
    /// - If a confirmed M1 or M4-A/C owns a wave, suppress redundant same-direction M3 within 16 bars.
    /// - Across any families, allow at most one same-direction primary annotation per 10-bar wave.
    static func deduplicateCrossFamily(_ annotations: [PlaybookV7Annotation], step: Double) -> [PlaybookV7Annotation] {
        func structuralRank(_ ann: PlaybookV7Annotation) -> Int {
            switch ann.kind {
            case .tl4hBreak, .htfSniper: return (ann.stage == .watching || ann.stage == .quietWatch) ? 320 : 460
            case .stretchMR: return 450
            case .m1a, .m1b, .m1c, .m1d:
                if ann.isValidatedEdge { return (ann.stage == .watching || ann.stage == .quietWatch) ? 300 : 440 }
                return (ann.stage == .watching || ann.stage == .quietWatch) ? 260 : 400
            case .m4a, .m4c: return 300
            case .m2a, .m2b, .m2c, .m2d: return 200
            case .m4b, .m4d: return 150
            case .m3a, .m3b: return ann.isInvalidated ? 80 : 100
            case .none: return 0
            }
        }

        let ordered = annotations.sorted { lhs, rhs in
            let lr = structuralRank(lhs), rr = structuralRank(rhs)
            if lr != rr { return lr > rr }
            return (lhs.triggerTime ?? lhs.originTime) < (rhs.triggerTime ?? rhs.originTime)
        }
        var deduped: [PlaybookV7Annotation] = []
        for ann in ordered {
            let t = ann.triggerTime ?? ann.originTime
            if ann.kind.family == "M2",
               let m1Idx = deduped.firstIndex(where: {
                   $0.kind.family == "M1" && $0.isLong == ann.isLong
                       && abs(($0.triggerTime ?? $0.originTime) - t) <= 12.0 * step
               }) {
                let existing = deduped[m1Idx]
                if !existing.originLabel.contains("+TL") {
                    let mergedTags = existing.score.tags.contains("TL4H") ? existing.score.tags : (existing.score.tags + ["TL4H"])
                    let mergedScore = PlaybookV7Score.make(
                        geometry: existing.score.geometry,
                        environment: existing.score.environment,
                        reasons: existing.score.reasons,
                        tags: mergedTags
                    )
                    deduped[m1Idx] = PlaybookV7Annotation(
                        rangeKey: existing.rangeKey, rangeTier: existing.rangeTier, isLiveRange: existing.isLiveRange,
                        kind: existing.kind, isLong: existing.isLong, stage: existing.stage,
                        badgeText: existing.badgeText + "+TL",
                        originTime: existing.originTime, originPrice: existing.originPrice,
                        originLabel: existing.originLabel.replacingOccurrences(of: existing.kind.rawValue, with: existing.kind.rawValue + "+TL"),
                        triggerTime: existing.triggerTime, triggerPrice: existing.triggerPrice, triggerLabel: existing.triggerLabel,
                        msbStartTime: existing.msbStartTime, msbEndTime: existing.msbEndTime,
                        msbPrice: existing.msbPrice, msbLabel: existing.msbLabel,
                        msbDashed: existing.msbDashed, is15mMSB: existing.is15mMSB,
                        zoneStartTime: existing.zoneStartTime, zoneEndTime: existing.zoneEndTime,
                        zoneLow: existing.zoneLow, zoneHigh: existing.zoneHigh,
                        zoneLabel: existing.zoneLabel, isDemandZone: existing.isDemandZone,
                        preSweepFVG: existing.preSweepFVG, displacementFVG: existing.displacementFVG,
                        retestTime: existing.retestTime, retestPrice: existing.retestPrice, retestLabel: existing.retestLabel,
                        targetTime: existing.targetTime, targetPrice: existing.targetPrice, targetLabel: existing.targetLabel,
                        movePct: existing.movePct, outsideCloseCount: existing.outsideCloseCount,
                        isSlowOut: existing.isSlowOut, isRecovery: existing.isRecovery,
                        isInvalidated: existing.isInvalidated, statusNote: existing.statusNote, score: mergedScore,
                        entryPrice: existing.entryPrice, stopLossPrice: existing.stopLossPrice,
                        target1RPrice: existing.target1RPrice, target2RPrice: existing.target2RPrice,
                        target3RPrice: existing.target3RPrice, isValidatedEdge: existing.isValidatedEdge
                    )
                }
                continue
            }

            if ann.kind.family == "M3",
               deduped.contains(where: {
                   ($0.kind.family == "M1" || $0.kind == .m4a || $0.kind == .m4c)
                       && $0.isLong == ann.isLong
                       && !$0.isInvalidated
                       && abs(($0.triggerTime ?? $0.originTime) - t) <= 16.0 * step
               }) {
                continue
            }

            let collides = deduped.contains { existing in
                existing.isLong == ann.isLong
                    && abs((existing.triggerTime ?? existing.originTime) - t) < 10.0 * step
            }
            if !collides {
                deduped.append(ann)
            }
        }
        deduped.sort { $0.originTime < $1.originTime }
        return deduped
    }

    // MARK: - 1) M1 Family Evaluator

    private struct M1Wave {
        let isLong: Bool
        let sweepIdx: Int
        let sweepTime: Double
        let sweepExtreme: Double
        let swept1618: Bool
        let anchorBound: Double
        let msbTime: Double
        let msbPrice: Double
        let is15mMSB: Bool
        let confirmIdx: Int?
        let outsideCloseCount: Int
        let isSlowOut: Bool
        let isConfirmed: Bool
    }

    private static func evaluateM1(
        win: EvalWindow,
        r0: Int,
        r1: Int,
        minPivotIdx: Int,
        isLive: Bool,
        bars: [Candle],
        atrSeries: [Double],
        isSH: [Bool],
        isSL: [Bool],
        ema20: [Double],
        ema50: [Double],
        m15Closed: [Candle],
        m15SH: [Bool],
        m15SL: [Bool],
        weeks: [V19WeekRange],
        monthRanges: [MonthFirstWeekRange],
        trendlines: [V19TrendlineRec],
        btcBars: [Candle],
        btcIdxMap: [Double: Int],
        btcEma20: [Double],
        btcEma50: [Double],
        isBTC: Bool,
        period: CandlePeriod,
        settings: PlaybookV7Settings
    ) -> [(priority: Int, ann: PlaybookV7Annotation, radar: PlaybookV7LiveRadar?)] {
        let step = period.seconds
        let minMovePct = minSignificantMovePct(for: period)
        let box = win.range
        var out: [(priority: Int, ann: PlaybookV7Annotation, radar: PlaybookV7LiveRadar?)] = []

        func runSide(isLong: Bool) -> [M1Wave] {
            if win.isRecovery && win.recoveryIsLong != isLong { return [] }
            var waves: [M1Wave] = []
            var armed = win.isRecovery || (box.initialSweep?.isLong == isLong)
            var sweeping = false
            var sweepIdx = r0
            var sweepTime = bars[r0].time
            var sweepExtreme = isLong ? Double.greatestFiniteMagnitude : -Double.greatestFiniteMagnitude
            var swept1618 = false
            var anchorBound = isLong ? box.low : box.high
            var msbTime = bars[r0].time
            var msbPrice = 0.0
            var is15mMSB = false
            var outsideCloses = 0
            var lastConfirmIdx = -100

            // Seed immediately from preserved confirmation-bar sweep so first wave is never lost.
            if !win.isRecovery, settings.preserveConfirmationSweep,
               let initSw = box.initialSweep, initSw.isLong == isLong {
                let sIdx = max(0, min(r0, PlaybookModelV3Engine.firstIndex(atOrAfter: initSw.sweepTime, in: bars)))
                if let msb = resolveMSB(
                    isLong: isLong, sweepIdx: sIdx, sweepTime: initSw.sweepTime, sweepExtreme: initSw.sweepPrice,
                    box: box, isRecovery: false, minPivotIdx: minPivotIdx, bars: bars,
                    isSH: isSH, isSL: isSL, m15Closed: m15Closed, m15SH: m15SH, m15SL: m15SL,
                    step: step, use15m: settings.use15mEarlyMSB
                ) {
                    armed = true
                    sweeping = true
                    sweepIdx = sIdx
                    sweepTime = initSw.sweepTime
                    sweepExtreme = initSw.sweepPrice
                    swept1618 = initSw.swept1618
                    anchorBound = isLong
                        ? (initSw.swept1618 ? box.lower1618 : box.low)
                        : (initSw.swept1618 ? box.upper1618 : box.high)
                    msbTime = msb.time
                    msbPrice = msb.price
                    is15mMSB = msb.is15m
                    outsideCloses = 0
                }
            }

            for i in r0...r1 {
                let b = bars[i]
                if b.time + step > win.endTime + 1.0 { break }

                if !armed {
                    if isLong {
                        if b.close > box.low || b.high >= box.low + 0.15 * box.span { armed = true }
                    } else {
                        if b.close < box.high || b.low <= box.high - 0.15 * box.span { armed = true }
                    }
                }
                guard armed else { continue }

                let pierced = isLong ? (b.low < box.low) : (b.high > box.high)
                if pierced && (i >= lastConfirmIdx + 3) {
                    let isNewExtreme = !sweeping || (isLong ? b.low < sweepExtreme : b.high > sweepExtreme)
                    if isNewExtreme {
                        let ext = isLong ? b.low : b.high
                        if let msb = resolveMSB(
                            isLong: isLong, sweepIdx: i, sweepTime: b.time, sweepExtreme: ext,
                            box: box, isRecovery: win.isRecovery, minPivotIdx: minPivotIdx, bars: bars,
                            isSH: isSH, isSL: isSL, m15Closed: m15Closed, m15SH: m15SH, m15SL: m15SL,
                            step: step, use15m: settings.use15mEarlyMSB
                        ) {
                            if !sweeping { outsideCloses = 0 }
                            sweeping = true
                            sweepIdx = i
                            sweepTime = b.time
                            sweepExtreme = ext
                            swept1618 = isLong ? (ext < box.lower1618) : (ext > box.upper1618)
                            anchorBound = {
                                if win.isRecovery { return isLong ? box.low : box.high }
                                if swept1618 { return isLong ? box.lower1618 : box.upper1618 }
                                return isLong ? box.low : box.high
                            }()
                            msbTime = msb.time
                            msbPrice = msb.price
                            is15mMSB = msb.is15m
                        }
                    }
                }

                if sweeping {
                    // Track consecutive closes strictly outside the boundary to flag slow acceptance (`SlowOut`).
                    let closedOutside = isLong ? (b.close < box.low) : (b.close > box.high)
                    if closedOutside {
                        outsideCloses += 1
                    }

                    // Check MSB + reclaim confirmation (including intrabar confirmation on bar >= sweepIdx).
                    let reclaimed = isLong ? (b.close > anchorBound) : (b.close < anchorBound)
                    let brokeMSB = isLong ? (b.close > msbPrice) : (b.close < msbPrice)
                    if i >= sweepIdx && (i > sweepIdx || !win.isRecovery) && reclaimed && brokeMSB {
                        let slowOut = !win.isRecovery && outsideCloses > settings.maxFastSweepOutsideBars
                        waves.append(M1Wave(
                            isLong: isLong,
                            sweepIdx: sweepIdx,
                            sweepTime: sweepTime,
                            sweepExtreme: sweepExtreme,
                            swept1618: swept1618,
                            anchorBound: anchorBound,
                            msbTime: msbTime,
                            msbPrice: msbPrice,
                            is15mMSB: is15mMSB,
                            confirmIdx: i,
                            outsideCloseCount: outsideCloses,
                            isSlowOut: slowOut,
                            isConfirmed: true
                        ))
                        sweeping = false
                        outsideCloses = 0
                        lastConfirmIdx = i
                        if win.isRecovery { break }
                    }
                }
            }

            if isLive && sweeping {
                let slowOut = !win.isRecovery && outsideCloses > settings.maxFastSweepOutsideBars
                waves.append(M1Wave(
                    isLong: isLong,
                    sweepIdx: sweepIdx,
                    sweepTime: sweepTime,
                    sweepExtreme: sweepExtreme,
                    swept1618: swept1618,
                    anchorBound: anchorBound,
                    msbTime: msbTime,
                    msbPrice: msbPrice,
                    is15mMSB: is15mMSB,
                    confirmIdx: nil,
                    outsideCloseCount: outsideCloses,
                    isSlowOut: slowOut,
                    isConfirmed: false
                ))
            }
            return Array(waves.suffix(3))
        }

        let allWaves = runSide(isLong: false) + runSide(isLong: true)
        for wave in allWaves {
            let kind = classifyM1Kind(
                isLong: wave.isLong, swept1618: wave.swept1618, sweepIdx: wave.sweepIdx,
                r0: r0, bars: bars, ema20: ema20, ema50: ema50, box: box, isRecovery: win.isRecovery
            )
            guard settings.isEnabled(kind) else { continue }

            let atr = max(atrSeries[min(wave.confirmIdx ?? r1, atrSeries.count - 1)], box.atrUnit, 1e-9)
            let preFVG = findFVG(
                bars: bars, step: step, isBullish: !wave.isLong,
                from: max(minPivotIdx, wave.sweepIdx - 6), to: wave.sweepIdx,
                endTime: min(win.endTime, bars[min(r1, (wave.confirmIdx ?? r1) + 8)].time),
                atr: atr, kind: .preSweep
            )

            if let cIdx = wave.confirmIdx {
                let confirmBar = bars[cIdx]
                let confirmCloseSec = confirmBar.time + step
                let obZone = findOrderBlockZone(
                    isLong: wave.isLong, sweepIdx: wave.sweepIdx, sweepExtreme: wave.sweepExtreme,
                    anchorBound: wave.anchorBound, atr: atr, bars: bars
                )
                let dispFVG = findFVG(
                    bars: bars, step: step, isBullish: wave.isLong,
                    from: wave.sweepIdx, to: min(r1, cIdx + 1),
                    endTime: min(win.endTime, confirmBar.time + 12.0 * step),
                    atr: atr, kind: .displacement
                )
                let retest = scanM1Retest(
                    isLong: wave.isLong, confirmIdx: cIdx, confirmCloseSec: confirmCloseSec,
                    obLow: obZone.low, obHigh: obZone.high, dispFVG: dispFVG,
                    sweepExtreme: wave.sweepExtreme, box: box, winEnd: win.endTime,
                    bars: bars, r1: r1, m15Closed: m15Closed, step: step,
                    windowHours: settings.retestWindowHours
                )
                let pastMidAtConfirm = wave.isLong ? (confirmBar.close >= box.midpoint) : (confirmBar.close <= box.midpoint)
                let invalidated = retest.invalidated != nil || (pastMidAtConfirm && retest.triggered == nil)
                let stage: PlaybookV7Stage = retest.triggered != nil ? .active : (invalidated ? .invalidated : .confirmed)

                let env = evaluateEnvironment(
                    isLong: wave.isLong, anchorPrice: wave.anchorBound, atTime: confirmBar.time,
                    tier: box.tier, atr: atr, emaBull: ema20[cIdx] >= ema50[cIdx],
                    weeks: weeks, monthRanges: monthRanges, trendlines: trendlines,
                    btcBars: btcBars, btcIdxMap: btcIdxMap, btcEma20: btcEma20, btcEma50: btcEma50,
                    isBTC: isBTC, hasSMT: false, isReversal: true, period: period
                )
                let score = scoreM1(
                    isSlowOut: wave.isSlowOut, hasOB: obZone.fromCandle,
                    hasDispFVG: dispFVG != nil, hasPreFVG: preFVG != nil,
                    hasRetest: retest.triggered != nil, is15mMSB: wave.is15mMSB,
                    swept1618: wave.swept1618, riskRatio: abs(wave.anchorBound - wave.sweepExtreme) / max(wave.anchorBound, 1e-9),
                    env: env
                )

                let outcomeStart = retest.triggered?.time ?? confirmBar.time
                let outcomePx = retest.triggered?.price ?? confirmBar.close
                let outcome = resolveCausalOutcome(
                    isLong: wave.isLong, fromTime: outcomeStart, entryPx: outcomePx,
                    bars: bars, r1: r1, isLive: isLive
                )
                let zoneEnd = retest.triggered.map { min(win.endTime, $0.time + 6.0 * step) }
                    ?? min(win.endTime, confirmBar.time + 10.0 * step)
                let statusNote = pastMidAtConfirm && retest.triggered == nil ? "已过中轴" : retest.invalidated

                // Validated Edge #2: Post-break ±1.618 liquidation recovery on 1H+ (51-symbol 404d audit: +0.056R net, +0.108R vs random)
                let isValidated1618 = win.isRecovery && period.seconds >= CandlePeriod.h1.seconds
                let recEntry = confirmBar.close
                let recSL = wave.isLong ? (wave.sweepExtreme - 0.15 * atr) : (wave.sweepExtreme + 0.15 * atr)
                let recRisk = abs(recEntry - recSL)
                let recRiskPct = recRisk / max(recEntry, 1e-9)
                let validRuler = isValidated1618 && recRiskPct >= 0.008 && recRiskPct <= 0.080
                let rec2R: Double? = validRuler ? (wave.isLong ? recEntry + 2.0 * recRisk : recEntry - 2.0 * recRisk) : nil
                let rec3R: Double? = validRuler ? (wave.isLong ? recEntry + 3.0 * recRisk : recEntry - 3.0 * recRisk) : nil
                let pillTitle: String = {
                    if isValidated1618 { return "\(kind.rawValue) · 1.618" }
                    return kind.rawValue + (wave.isSlowOut ? " · 慢扫" : (env.tags.contains("TL4H") ? "+TL" : ""))
                }()

                let ann = PlaybookV7Annotation(
                    rangeKey: box.id,
                    rangeTier: box.tier,
                    isLiveRange: isLive,
                    kind: kind,
                    isLong: wave.isLong,
                    stage: stage,
                    badgeText: isValidated1618 ? "\(kind.rawValue)·1.618" : kind.rawValue,
                    originTime: wave.sweepTime,
                    originPrice: wave.sweepExtreme,
                    originLabel: pillTitle,
                    triggerTime: confirmBar.time,
                    triggerPrice: confirmBar.close,
                    triggerLabel: wave.is15mMSB ? "15m MSB" : "MSB 确认",
                    msbStartTime: wave.msbTime,
                    msbEndTime: min(win.endTime, confirmBar.time + 3.0 * step),
                    msbPrice: wave.msbPrice,
                    msbLabel: (wave.is15mMSB ? "15m MSB " : "MSB ") + fmtPrice(wave.msbPrice, isBTC: isBTC),
                    msbDashed: false,
                    is15mMSB: wave.is15mMSB,
                    zoneStartTime: obZone.startTime,
                    zoneEndTime: max(confirmBar.time + 2.0 * step, zoneEnd),
                    zoneLow: obZone.low,
                    zoneHigh: obZone.high,
                    zoneLabel: wave.isLong ? "OB Demand" : "OB Supply",
                    isDemandZone: wave.isLong,
                    preSweepFVG: preFVG,
                    displacementFVG: dispFVG,
                    retestTime: retest.triggered?.time,
                    retestPrice: retest.triggered?.price,
                    retestLabel: retest.triggered.map { ($0.fromFVG ? "FVG 回踩 " : "OB 回踩 ") + fmtPrice($0.price, isBTC: isBTC) },
                    targetTime: outcome.pct >= minMovePct ? outcome.time : nil,
                    targetPrice: outcome.pct >= minMovePct ? outcome.price : nil,
                    targetLabel: outcome.pct >= minMovePct ? outcome.label : nil,
                    movePct: outcome.pct,
                    outsideCloseCount: wave.outsideCloseCount,
                    isSlowOut: wave.isSlowOut,
                    isRecovery: win.isRecovery,
                    isInvalidated: invalidated,
                    statusNote: statusNote,
                    score: score,
                    entryPrice: validRuler ? recEntry : nil,
                    stopLossPrice: validRuler ? recSL : nil,
                    target2RPrice: rec2R,
                    target3RPrice: rec3R,
                    isValidatedEdge: isValidated1618
                )
                let riskDetail: String = {
                    if let r2 = rec2R, let r3 = rec3R {
                        return String(format: "SL %@ (-%.2f%%) · 2R %@ / 3R %@",
                                      fmtPrice(recSL, isBTC: isBTC), recRiskPct * 100.0,
                                      fmtPrice(r2, isBTC: isBTC), fmtPrice(r3, isBTC: isBTC))
                    }
                    return "防守 \(fmtPrice(wave.sweepExtreme, isBTC: isBTC)) · 中轴 \(fmtPrice(box.midpoint, isBTC: isBTC))"
                }()
                let radar: PlaybookV7LiveRadar? = isLive ? PlaybookV7LiveRadar(
                    rangeKey: box.id,
                    timeframeLabel: period.label,
                    rangeSummary: "\(box.tier.label) · \(win.isRecovery ? "±1.618 清算恢复" : box.phase.label) \(fmtPrice(box.low, isBTC: isBTC))–\(fmtPrice(box.high, isBTC: isBTC))",
                    resonanceSummary: env.summary,
                    kind: kind,
                    stage: stage,
                    badgeText: isValidated1618 ? "\(kind.rawValue)·1.618" : kind.rawValue,
                    headline: stage == .active
                        ? "OB/FVG 回踩拒收 · \(wave.isLong ? "多头" : "空头")运行中"
                        : (stage == .invalidated ? "\(kind.rawValue) 已结束（\(statusNote ?? "失效")）" : "已破\(wave.is15mMSB ? " 15m " : " ")MSB · 等待回踩或确认跟进"),
                    triggerDetail: "参考入场 \(fmtPrice(confirmBar.close, isBTC: isBTC)) · MSB \(fmtPrice(wave.msbPrice, isBTC: isBTC))",
                    riskTargetDetail: riskDetail,
                    warningNote: wave.isSlowOut ? "边界外停留 \(wave.outsideCloseCount) 根（慢扫）" : nil,
                    score: score,
                    isLong: wave.isLong
                ) : nil
                let prio = (isValidated1618 ? 102 : 92) + (stage == .active ? 6 : 0)
                out.append((prio, ann, radar))
            } else if isLive {
                // Live watching or quietWatch (recovery requires rejection structure before escalating).
                let hasRejection = hasStabilizationRejection(
                    isLong: wave.isLong, sweepIdx: wave.sweepIdx, r1: r1,
                    bars: bars, m15Closed: m15Closed, m15SH: m15SH, m15SL: m15SL, step: step
                )
                let stage: PlaybookV7Stage = (win.isRecovery && !hasRejection) ? .quietWatch : .watching
                let env = evaluateEnvironment(
                    isLong: wave.isLong, anchorPrice: wave.anchorBound, atTime: bars[r1].time,
                    tier: box.tier, atr: atr, emaBull: ema20[r1] >= ema50[r1],
                    weeks: weeks, monthRanges: monthRanges, trendlines: trendlines,
                    btcBars: btcBars, btcIdxMap: btcIdxMap, btcEma20: btcEma20, btcEma50: btcEma50,
                    isBTC: isBTC, hasSMT: false, isReversal: true, period: period
                )
                let score = scoreM1(
                    isSlowOut: wave.isSlowOut, hasOB: false, hasDispFVG: false,
                    hasPreFVG: preFVG != nil, hasRetest: false, is15mMSB: wave.is15mMSB,
                    swept1618: wave.swept1618, riskRatio: abs(wave.anchorBound - wave.sweepExtreme) / max(wave.anchorBound, 1e-9),
                    env: env
                )
                let ann = PlaybookV7Annotation(
                    rangeKey: box.id,
                    rangeTier: box.tier,
                    isLiveRange: true,
                    kind: kind,
                    isLong: wave.isLong,
                    stage: stage,
                    badgeText: kind.rawValue,
                    originTime: wave.sweepTime,
                    originPrice: wave.sweepExtreme,
                    originLabel: stage == .quietWatch ? "\(kind.rawValue) 观察" : kind.rawValue,
                    triggerTime: nil,
                    triggerPrice: nil,
                    triggerLabel: nil,
                    msbStartTime: wave.msbTime,
                    msbEndTime: min(win.endTime, bars[r1].time + 10.0 * step),
                    msbPrice: wave.msbPrice,
                    msbLabel: (wave.is15mMSB ? "15m MSB " : "MSB ") + fmtPrice(wave.msbPrice, isBTC: isBTC),
                    msbDashed: true,
                    is15mMSB: wave.is15mMSB,
                    zoneStartTime: nil,
                    zoneEndTime: nil,
                    zoneLow: nil,
                    zoneHigh: nil,
                    zoneLabel: nil,
                    isDemandZone: wave.isLong,
                    preSweepFVG: preFVG,
                    displacementFVG: nil,
                    retestTime: nil,
                    retestPrice: nil,
                    retestLabel: nil,
                    targetTime: nil,
                    targetPrice: nil,
                    targetLabel: nil,
                    movePct: 0,
                    outsideCloseCount: wave.outsideCloseCount,
                    isSlowOut: wave.isSlowOut,
                    isRecovery: win.isRecovery,
                    isInvalidated: false,
                    statusNote: stage == .quietWatch ? "未现止跌/滞涨结构" : nil,
                    score: score,
                    isValidatedEdge: win.isRecovery && period.seconds >= CandlePeriod.h1.seconds
                )
                let radar = PlaybookV7LiveRadar(
                    rangeKey: box.id,
                    timeframeLabel: period.label,
                    rangeSummary: "\(box.tier.label) · \(win.isRecovery ? "破位恢复" : box.phase.label) \(fmtPrice(box.low, isBTC: isBTC))–\(fmtPrice(box.high, isBTC: isBTC))",
                    resonanceSummary: env.summary,
                    kind: kind,
                    stage: stage,
                    badgeText: stage == .quietWatch ? "\(kind.rawValue) 极值观察" : "\(kind.rawValue) 监控中",
                    headline: stage == .quietWatch
                        ? "已触 \(wave.isLong ? "-1.618" : "+1.618") · 动能未止，暂仅观察"
                        : "已扫\(wave.swept1618 ? (wave.isLong ? " -1.618" : " +1.618") : "边界") · 等待收盘破 MSB",
                    triggerDetail: "待破\(wave.is15mMSB ? " 15m " : " ")MSB \(fmtPrice(wave.msbPrice, isBTC: isBTC))",
                    riskTargetDetail: "防守 \(fmtPrice(wave.sweepExtreme, isBTC: isBTC)) · 中轴 \(fmtPrice(box.midpoint, isBTC: isBTC))",
                    warningNote: stage == .quietWatch ? "顺势动能仍强 · 严禁左侧接刀" : "尚未破 MSB · 禁止提前摸顶抄底",
                    score: score,
                    isLong: wave.isLong
                )
                out.append((stage == .quietWatch ? 35 : 64, ann, radar))
            }
        }
        return out
    }

    // MARK: - 2) M2 Family Evaluator (Symmetric Resistance + Support 4H Trendlines, ATR-Normalized)

    private static func evaluateM2(
        win: EvalWindow,
        r0: Int,
        r1: Int,
        isLive: Bool,
        bars: [Candle],
        atrSeries: [Double],
        ema20: [Double],
        ema50: [Double],
        weeks: [V19WeekRange],
        monthRanges: [MonthFirstWeekRange],
        trendlines: [V19TrendlineRec],
        btcBars: [Candle],
        btcIdxMap: [Double: Int],
        btcEma20: [Double],
        btcEma50: [Double],
        isBTC: Bool,
        period: CandlePeriod,
        settings: PlaybookV7Settings
    ) -> [(priority: Int, ann: PlaybookV7Annotation, radar: PlaybookV7LiveRadar?)] {
        let step = period.seconds
        let minMovePct = minSignificantMovePct(for: period)
        let box = win.range
        let nowTime = bars[r1].time
        var out: [(priority: Int, ann: PlaybookV7Annotation, radar: PlaybookV7LiveRadar?)] = []

        func scanTrendline(isSupport: Bool) {
            let allowBreak = isSupport ? settings.isEnabled(.m2c) : settings.isEnabled(.m2a)
            let allowFake = isSupport ? settings.isEnabled(.m2b) : settings.isEnabled(.m2d)
            guard allowBreak || allowFake else { return }

            let cands = trendlines.filter {
                $0.isSupport == isSupport && nowTime >= $0.bornTime && nowTime <= $0.endTime + max(24 * 3600.0, win.endTime - win.startTime)
            }
            guard let tl = cands.last(where: \.isLive) ?? cands.last else { return }

            var firstBreakIdx: Int?
            for i in r0...r1 {
                guard bars[i].time >= tl.bornTime else { continue }
                let tlp = tl.price(at: bars[i].time)
                guard tlp.isFinite, tlp > 0 else { continue }
                let atr = max(atrSeries[i], box.atrUnit, 1e-9)
                if isSupport {
                    if bars[i].close < tlp - 0.15 * atr { firstBreakIdx = i; break }
                } else {
                    if bars[i].close > tlp + 0.15 * atr { firstBreakIdx = i; break }
                }
            }
            guard var bi = firstBreakIdx else { return }

            var postExt = isSupport ? bars[bi].low : bars[bi].high
            var postExtIdx = bi
            var retestIdx: Int?
            var retestVal = isSupport ? -Double.greatestFiniteMagnitude : Double.greatestFiniteMagnitude
            var microMsbIdx: Int?
            var fakeoutIdx: Int?

            if bi < r1 {
                for k in (bi + 1)...r1 {
                    let tlp = tl.price(at: bars[k].time)
                    guard tlp.isFinite, tlp > 0 else { continue }
                    let atr = max(atrSeries[k], box.atrUnit, 1e-9)

                    if let fi = fakeoutIdx, k > fi {
                        let reBroke = isSupport ? (bars[k].close < tlp - 0.15 * atr) : (bars[k].close > tlp + 0.15 * atr)
                        if reBroke {
                            bi = k
                            postExt = isSupport ? bars[k].low : bars[k].high
                            postExtIdx = k
                            retestIdx = nil
                            retestVal = isSupport ? -Double.greatestFiniteMagnitude : Double.greatestFiniteMagnitude
                            microMsbIdx = nil
                            fakeoutIdx = nil
                            continue
                        }
                    }

                    if fakeoutIdx == nil {
                        let isFake = isSupport
                            ? (bars[k].close > tlp + 0.35 * atr && bars[k].close > bars[bi].high)
                            : (bars[k].close < tlp - 0.35 * atr && bars[k].close < bars[bi].low)
                        if isFake { fakeoutIdx = k }
                    }

                    let touchedTL = isSupport
                        ? (bars[k].high >= tlp - 0.55 * atr && bars[k].close <= tlp + 0.30 * atr)
                        : (bars[k].low <= tlp + 0.55 * atr && bars[k].close >= tlp - 0.30 * atr)
                    if retestIdx == nil && touchedTL {
                        retestIdx = k
                        retestVal = isSupport ? bars[k].high : bars[k].low
                    } else if let ri = retestIdx {
                        if isSupport {
                            if bars[k].high > retestVal && bars[k].close <= tlp + 0.30 * atr {
                                retestVal = bars[k].high; retestIdx = k
                            }
                            if k > ri && microMsbIdx == nil && bars[k].close < postExt { microMsbIdx = k }
                        } else {
                            if bars[k].low < retestVal && bars[k].close >= tlp - 0.30 * atr {
                                retestVal = bars[k].low; retestIdx = k
                            }
                            if k > ri && microMsbIdx == nil && bars[k].close > postExt { microMsbIdx = k }
                        }
                    }

                    if retestIdx == nil {
                        if isSupport && bars[k].low < postExt { postExt = bars[k].low; postExtIdx = k }
                        if !isSupport && bars[k].high > postExt { postExt = bars[k].high; postExtIdx = k }
                    }
                }
            }

            // Fakeout Trap: M2-D (resistance fakeout short) or M2-B (support fakeout long)
            if allowFake, let fi = fakeoutIdx, microMsbIdx == nil {
                let kind: PlaybookV7ModelKind = isSupport ? .m2b : .m2d
                let isLong = isSupport
                let atr = max(atrSeries[fi], box.atrUnit, 1e-9)
                let env = evaluateEnvironment(
                    isLong: isLong, anchorPrice: postExt, atTime: bars[fi].time, tier: box.tier,
                    atr: atr, emaBull: ema20[fi] >= ema50[fi], weeks: weeks, monthRanges: monthRanges,
                    trendlines: trendlines, btcBars: btcBars, btcIdxMap: btcIdxMap,
                    btcEma20: btcEma20, btcEma50: btcEma50, isBTC: isBTC, hasSMT: false, isReversal: true, period: period
                )
                let score = PlaybookV7Score.make(
                    geometry: 44,
                    environment: env.points,
                    reasons: ["TL4H Trap +44"] + env.reasons,
                    tags: ["TL4H", "假破"] + env.tags
                )
                let outcome = resolveCausalOutcome(isLong: isLong, fromTime: bars[fi].time, entryPx: bars[fi].close, bars: bars, r1: r1, isLive: isLive)
                let msbPx = isSupport ? bars[bi].high : bars[bi].low
                let ann = PlaybookV7Annotation(
                    rangeKey: box.id, rangeTier: box.tier, isLiveRange: isLive,
                    kind: kind, isLong: isLong, stage: .trap, badgeText: kind.rawValue,
                    originTime: bars[postExtIdx].time, originPrice: postExt, originLabel: kind.rawValue,
                    triggerTime: bars[fi].time, triggerPrice: bars[fi].close, triggerLabel: "假破确认",
                    msbStartTime: bars[bi].time, msbEndTime: min(win.endTime, bars[fi].time + 3.0 * step),
                    msbPrice: msbPx, msbLabel: "MSB \(fmtPrice(msbPx, isBTC: isBTC))", msbDashed: false, is15mMSB: false,
                    zoneStartTime: bars[bi].time, zoneEndTime: min(win.endTime, bars[fi].time + 6.0 * step),
                    zoneLow: min(msbPx, postExt), zoneHigh: max(msbPx, postExt),
                    zoneLabel: isLong ? "Trap Demand" : "Trap Supply", isDemandZone: isLong,
                    preSweepFVG: nil, displacementFVG: nil,
                    retestTime: nil, retestPrice: nil, retestLabel: nil,
                    targetTime: outcome.pct >= minMovePct ? outcome.time : nil,
                    targetPrice: outcome.pct >= minMovePct ? outcome.price : nil,
                    targetLabel: outcome.pct >= minMovePct ? outcome.label : nil,
                    movePct: outcome.pct, outsideCloseCount: 0, isSlowOut: false,
                    isRecovery: false, isInvalidated: false, statusNote: nil, score: score
                )
                let radar: PlaybookV7LiveRadar? = isLive ? PlaybookV7LiveRadar(
                    rangeKey: box.id, timeframeLabel: period.label,
                    rangeSummary: "\(box.tier.label) · 4H \(isSupport ? "支撑" : "阻力")趋势线",
                    resonanceSummary: env.summary, kind: kind, stage: .trap, badgeText: "\(kind.rawValue) 假破陷阱",
                    headline: isSupport ? "4H 支撑线假跌破收回 · 空头陷阱" : "4H 阻力线假突破跌回 · 多头陷阱",
                    triggerDetail: "确认收盘 \(fmtPrice(bars[fi].close, isBTC: isBTC)) · 极值 \(fmtPrice(postExt, isBTC: isBTC))",
                    riskTargetDetail: "防守 \(fmtPrice(postExt, isBTC: isBTC))",
                    warningNote: isSupport ? "假跌破陷阱 · 切勿追空" : "假突破陷阱 · 切勿追多",
                    score: score, isLong: isLong
                ) : nil
                out.append((80, ann, radar))
            } else if allowBreak, fakeoutIdx == nil, let bk = microMsbIdx, let ri = retestIdx {
                // Confirmed Breakout + Retest + Micro-MSB: M2-A (long) or M2-C (short)
                let kind: PlaybookV7ModelKind = isSupport ? .m2c : .m2a
                let isLong = !isSupport
                let atr = max(atrSeries[bk], box.atrUnit, 1e-9)
                let dispFVG = findFVG(
                    bars: bars, step: step, isBullish: isLong,
                    from: ri, to: min(r1, bk + 1),
                    endTime: min(win.endTime, bars[bk].time + 10.0 * step),
                    atr: atr, kind: .displacement
                )
                let env = evaluateEnvironment(
                    isLong: isLong, anchorPrice: retestVal, atTime: bars[bk].time, tier: box.tier,
                    atr: atr, emaBull: ema20[bk] >= ema50[bk], weeks: weeks, monthRanges: monthRanges,
                    trendlines: trendlines, btcBars: btcBars, btcIdxMap: btcIdxMap,
                    btcEma20: btcEma20, btcEma50: btcEma50, isBTC: isBTC, hasSMT: false, isReversal: false, period: period
                )
                let geom = 42 + (dispFVG != nil ? 12 : 0)
                let score = PlaybookV7Score.make(
                    geometry: geom,
                    environment: env.points,
                    reasons: ["TL4H Break+Retest +42"] + (dispFVG != nil ? ["DispFVG +12"] : []) + env.reasons,
                    tags: ["TL4H"] + (dispFVG != nil ? ["Disp-FVG"] : []) + env.tags
                )
                let outcome = resolveCausalOutcome(isLong: isLong, fromTime: bars[bk].time, entryPx: bars[bk].close, bars: bars, r1: r1, isLive: isLive)
                let ann = PlaybookV7Annotation(
                    rangeKey: box.id, rangeTier: box.tier, isLiveRange: isLive,
                    kind: kind, isLong: isLong, stage: .active, badgeText: kind.rawValue,
                    originTime: bars[bi].time, originPrice: tl.price(at: bars[bi].time), originLabel: kind.rawValue,
                    triggerTime: bars[bk].time, triggerPrice: bars[bk].close, triggerLabel: "破线启动",
                    msbStartTime: bars[postExtIdx].time, msbEndTime: min(win.endTime, bars[bk].time + 3.0 * step),
                    msbPrice: postExt, msbLabel: "MSB \(fmtPrice(postExt, isBTC: isBTC))", msbDashed: false, is15mMSB: false,
                    zoneStartTime: bars[ri].time, zoneEndTime: min(win.endTime, bars[bk].time + 6.0 * step),
                    zoneLow: min(retestVal, postExt), zoneHigh: max(retestVal, postExt),
                    zoneLabel: isLong ? "TL Demand" : "TL Supply", isDemandZone: isLong,
                    preSweepFVG: nil, displacementFVG: dispFVG,
                    retestTime: bars[ri].time, retestPrice: retestVal, retestLabel: "回踩 \(fmtPrice(retestVal, isBTC: isBTC))",
                    targetTime: outcome.pct >= minMovePct ? outcome.time : nil,
                    targetPrice: outcome.pct >= minMovePct ? outcome.price : nil,
                    targetLabel: outcome.pct >= minMovePct ? outcome.label : nil,
                    movePct: outcome.pct, outsideCloseCount: 0, isSlowOut: false,
                    isRecovery: false, isInvalidated: false, statusNote: nil, score: score
                )
                let radar: PlaybookV7LiveRadar? = isLive ? PlaybookV7LiveRadar(
                    rangeKey: box.id, timeframeLabel: period.label,
                    rangeSummary: "\(box.tier.label) · 4H \(isSupport ? "支撑" : "阻力")趋势线",
                    resonanceSummary: env.summary, kind: kind, stage: .active, badgeText: "\(kind.rawValue) 破线\(isLong ? "多" : "空")",
                    headline: "4H \(isSupport ? "支撑" : "阻力")线回踩确认 · 微结构 MSB 启动",
                    triggerDetail: "确认收盘 \(fmtPrice(bars[bk].close, isBTC: isBTC)) · 回踩 \(fmtPrice(retestVal, isBTC: isBTC))",
                    riskTargetDetail: "防守 \(fmtPrice(retestVal, isBTC: isBTC))",
                    warningNote: nil, score: score, isLong: isLong
                ) : nil
                out.append((85, ann, radar))
            }
        }

        scanTrendline(isSupport: false)
        scanTrendline(isSupport: true)
        return out
    }

    // MARK: - 3) M3 Family Evaluator (No Retrospective Filter + Displacement + Hold vs Reclaim)

    private static func evaluateM3(
        win: EvalWindow,
        r0: Int,
        r1: Int,
        isLive: Bool,
        bars: [Candle],
        atrSeries: [Double],
        ema20: [Double],
        ema50: [Double],
        m15Closed: [Candle],
        weeks: [V19WeekRange],
        monthRanges: [MonthFirstWeekRange],
        trendlines: [V19TrendlineRec],
        btcBars: [Candle],
        btcIdxMap: [Double: Int],
        btcEma20: [Double],
        btcEma50: [Double],
        isBTC: Bool,
        period: CandlePeriod,
        settings: PlaybookV7Settings
    ) -> [(priority: Int, ann: PlaybookV7Annotation, radar: PlaybookV7LiveRadar?)] {
        let step = period.seconds
        let minMovePct = minSignificantMovePct(for: period)
        let box = win.range
        var out: [(priority: Int, ann: PlaybookV7Annotation, radar: PlaybookV7LiveRadar?)] = []

        func scanSide(isLong: Bool) {
            let kind: PlaybookV7ModelKind = isLong ? .m3a : .m3b
            guard settings.isEnabled(kind) else { return }

            // Require genuine causal displacement close beyond boundary + strong candle close + aligned cloud.
            var breakIdx: Int?
            for i in r0...r1 {
                let b = bars[i]
                let atr = max(atrSeries[i], box.atrUnit, 1e-9)
                let barSpan = max(b.high - b.low, 1e-9)
                if isLong {
                    let closePos = (b.close - b.low) / barSpan
                    if ema20[i] >= ema50[i], b.close > b.open,
                       b.close >= box.high + 0.35 * atr, closePos >= 0.65 {
                        breakIdx = i; break
                    }
                } else {
                    let closePos = (b.high - b.close) / barSpan
                    if ema20[i] <= ema50[i], b.close < b.open,
                       b.close <= box.low - 0.35 * atr, closePos >= 0.65 {
                        breakIdx = i; break
                    }
                }
            }
            guard let bi = breakIdx else { return }

            let breakBar = bars[bi]
            let atr = max(atrSeries[bi], box.atrUnit, 1e-9)
            let neckline = isLong ? box.high : box.low

            // Defense pivot sits strictly at or before the break bar (never presented as the entry trigger).
            var defIdx = max(r0, bi - 6)
            for k in defIdx...bi {
                if isLong ? (bars[k].low < bars[defIdx].low) : (bars[k].high > bars[defIdx].high) {
                    defIdx = k
                }
            }
            let defPx = isLong ? bars[defIdx].low : bars[defIdx].high

            let dispFVG = findFVG(
                bars: bars, step: step, isBullish: isLong,
                from: max(r0, bi - 1), to: min(r1, bi + 1),
                endTime: min(win.endTime, breakBar.time + 10.0 * step),
                atr: atr, kind: .displacement
            )

            // Hold vs Reclaim hard cut on closed post-break bars (prefer 15m when aligned).
            let holdCheck = scanM3HoldRetest(
                isLong: isLong, breakIdx: bi, breakCloseSec: breakBar.time + step,
                neckline: neckline, atr: atr, bars: bars, r1: r1, m15Closed: m15Closed,
                step: step, winEnd: win.endTime
            )

            let stage: PlaybookV7Stage = {
                if holdCheck.reclaimed { return .invalidated }
                if holdCheck.held != nil { return .active }
                return .confirmed
            }()

            let env = evaluateEnvironment(
                isLong: isLong, anchorPrice: neckline, atTime: breakBar.time, tier: box.tier,
                atr: atr, emaBull: ema20[bi] >= ema50[bi], weeks: weeks, monthRanges: monthRanges,
                trendlines: trendlines, btcBars: btcBars, btcIdxMap: btcIdxMap,
                btcEma20: btcEma20, btcEma50: btcEma50, isBTC: isBTC, hasSMT: false, isReversal: false, period: period
            )
            let geom = 25 + 15 + (dispFVG != nil ? 12 : 0) + (holdCheck.held != nil ? 8 : 0)
            let score = PlaybookV7Score.make(
                geometry: holdCheck.reclaimed ? max(15, geom - 20) : geom,
                environment: env.points,
                reasons: ["位移突破 +40"]
                    + (dispFVG != nil ? ["DispFVG +12"] : [])
                    + (holdCheck.held != nil ? ["颈线外守住 +8"] : [])
                    + (holdCheck.reclaimed ? ["退回颈线 -20"] : [])
                    + env.reasons,
                tags: ["位移"]
                    + (dispFVG != nil ? ["Disp-FVG"] : [])
                    + (holdCheck.held != nil ? ["Hold"] : [])
                    + (holdCheck.reclaimed ? ["退回失效"] : [])
                    + env.tags
            )

            // Zero retrospective filtering: outcome is always computed honestly from the causal trigger/retest bar.
            let entryT = holdCheck.held?.time ?? breakBar.time
            let entryPx = holdCheck.held?.price ?? breakBar.close
            let outcome = resolveCausalOutcome(isLong: isLong, fromTime: entryT, entryPx: entryPx, bars: bars, r1: r1, isLive: isLive)

            let ann = PlaybookV7Annotation(
                rangeKey: box.id, rangeTier: box.tier, isLiveRange: isLive,
                kind: kind, isLong: isLong, stage: stage, badgeText: kind.rawValue,
                originTime: bars[defIdx].time, originPrice: defPx,
                originLabel: "\(kind.rawValue) 防守",
                triggerTime: breakBar.time, triggerPrice: breakBar.close,
                triggerLabel: kind.rawValue + (holdCheck.reclaimed ? " · 退回失效" : ""),
                msbStartTime: bars[max(r0, bi - 3)].time,
                msbEndTime: min(win.endTime, breakBar.time + 3.0 * step),
                msbPrice: neckline,
                msbLabel: "Break " + fmtPrice(neckline, isBTC: isBTC),
                msbDashed: false, is15mMSB: false,
                zoneStartTime: nil,
                zoneEndTime: nil,
                zoneLow: nil,
                zoneHigh: nil,
                zoneLabel: nil,
                isDemandZone: isLong,
                preSweepFVG: nil,
                displacementFVG: dispFVG,
                retestTime: holdCheck.held?.time,
                retestPrice: holdCheck.held?.price,
                retestLabel: holdCheck.held.map { "Hold " + fmtPrice($0.price, isBTC: isBTC) },
                targetTime: !holdCheck.reclaimed && outcome.pct >= minMovePct ? outcome.time : nil,
                targetPrice: !holdCheck.reclaimed && outcome.pct >= minMovePct ? outcome.price : nil,
                targetLabel: !holdCheck.reclaimed && outcome.pct >= minMovePct ? outcome.label : nil,
                movePct: outcome.pct,
                outsideCloseCount: 0, isSlowOut: false, isRecovery: false,
                isInvalidated: holdCheck.reclaimed,
                statusNote: holdCheck.reclaimed ? "回踩退回颈线内侧" : nil,
                score: score
            )
            let radar: PlaybookV7LiveRadar? = isLive ? PlaybookV7LiveRadar(
                rangeKey: box.id, timeframeLabel: period.label,
                rangeSummary: "\(box.tier.label) · 顺\(isLong ? "绿云" : "红云")位移突破",
                resonanceSummary: env.summary, kind: kind, stage: stage,
                badgeText: holdCheck.reclaimed ? "\(kind.rawValue) 已失效" : "\(kind.rawValue) 位移\(isLong ? "多" : "空")",
                headline: holdCheck.reclaimed
                    ? "回踩收盘退回颈线内侧 · 延续失效"
                    : (holdCheck.held != nil ? "首次回踩守住颈线外侧 · 趋势延续中" : "强位移突破边界 · 等待颈线外回踩守住"),
                triggerDetail: "确认收盘 \(fmtPrice(breakBar.close, isBTC: isBTC)) · 颈线 \(fmtPrice(neckline, isBTC: isBTC))",
                riskTargetDetail: "防守 \(fmtPrice(defPx, isBTC: isBTC)) · 扩展 \(fmtPrice(isLong ? box.upper1618 : box.lower1618, isBTC: isBTC))",
                warningNote: holdCheck.reclaimed ? "假突破退回 · 禁止按 M3 接盘" : "若收盘退回 \(fmtPrice(neckline, isBTC: isBTC)) 内侧即失效",
                score: score, isLong: isLong
            ) : nil
            out.append((holdCheck.reclaimed ? 45 : (holdCheck.held != nil ? 86 : 74), ann, radar))
        }

        scanSide(isLong: true)
        scanSide(isLong: false)
        return out
    }

    // MARK: - 4) M4 Family Evaluator (Rolling Causal Volatility-Adaptive Flush/Squeeze + Leader Cloud)

    private static func evaluateM4(
        win: EvalWindow,
        r0: Int,
        r1: Int,
        isLive: Bool,
        bars: [Candle],
        atrSeries: [Double],
        isSH: [Bool],
        isSL: [Bool],
        ema20: [Double],
        ema50: [Double],
        weeks: [V19WeekRange],
        monthRanges: [MonthFirstWeekRange],
        trendlines: [V19TrendlineRec],
        btcBars: [Candle],
        btcIdxMap: [Double: Int],
        btcEma20: [Double],
        btcEma50: [Double],
        isBTC: Bool,
        period: CandlePeriod,
        settings: PlaybookV7Settings
    ) -> [(priority: Int, ann: PlaybookV7Annotation, radar: PlaybookV7LiveRadar?)] {
        let step = period.seconds
        let minMovePct = minSignificantMovePct(for: period)
        let box = win.range
        var out: [(priority: Int, ann: PlaybookV7Annotation, radar: PlaybookV7LiveRadar?)] = []

        // Rolling causal flush/squeeze scanner (no window-global min/max lookahead).
        func scanClimax(isLong: Bool) {
            let kind: PlaybookV7ModelKind = isLong ? .m4a : .m4c
            guard settings.isEnabled(kind) else { return }

            var climaxIdx: Int?
            var climaxPx = 0.0
            var bouncePivotIdx: Int?
            var bouncePivotPx = 0.0
            var secondIdx: Int?
            var secondPx = 0.0

            for i in r0...r1 {
                let b = bars[i]
                let atr = max(atrSeries[i], box.atrUnit, 1e-9)
                let baseClimaxPct = max(1.0, 3.5 * timeframeScale(for: period))
                let dynThresholdPct = max(baseClimaxPct, 4.0 * (atr / max(b.close, 1e-9) * 100.0))

                // Detect rolling 24-bar volatility-scaled flush (< box.low) or blowoff (> box.high).
                let lookStart = max(0, i - 24)
                if isLong {
                    let preHigh = (lookStart...i).map { bars[$0].high }.max() ?? b.high
                    let dropPct = (preHigh - b.low) / max(preHigh, 1e-9) * 100.0
                    if dropPct >= dynThresholdPct && b.low < box.low {
                        if climaxIdx == nil || b.low < climaxPx {
                            climaxIdx = i; climaxPx = b.low
                            bouncePivotIdx = nil; secondIdx = nil
                        }
                    }
                } else {
                    let preLow = (lookStart...i).map { bars[$0].low }.min() ?? b.low
                    let surgePct = (b.high - preLow) / max(preLow, 1e-9) * 100.0
                    if surgePct >= dynThresholdPct && b.high > box.high {
                        if climaxIdx == nil || b.high > climaxPx {
                            climaxIdx = i; climaxPx = b.high
                            bouncePivotIdx = nil; secondIdx = nil
                        }
                    }
                }

                guard let cIdx = climaxIdx else { continue }

                // Step 2: Wait for a causal 2/2 bounce pivot confirmed strictly at `p + 2 <= i`.
                if bouncePivotIdx == nil && i >= cIdx + 4 {
                    let p = i - 2
                    if p >= cIdx + 2 {
                        if isLong && isSH[p] && (bars[p].high - climaxPx) >= 1.5 * atr {
                            bouncePivotIdx = p; bouncePivotPx = bars[p].high
                            secondIdx = nil; secondPx = Double.greatestFiniteMagnitude
                        } else if !isLong && isSL[p] && (climaxPx - bars[p].low) >= 1.5 * atr {
                            bouncePivotIdx = p; bouncePivotPx = bars[p].low
                            secondIdx = nil; secondPx = -Double.greatestFiniteMagnitude
                        }
                    }
                }

                // Step 3: Track >=30% pullback Higher Low / Lower High and causal MSB break.
                if let bpIdx = bouncePivotIdx, i > bpIdx + 1 {
                    if isLong {
                        if b.low <= climaxPx {
                            climaxIdx = i; climaxPx = b.low
                            bouncePivotIdx = nil; secondIdx = nil
                            continue
                        }
                        if secondIdx == nil || b.low < secondPx {
                            secondIdx = i; secondPx = b.low
                        }
                        if let sIdx = secondIdx, i > sIdx,
                           secondPx <= bouncePivotPx - 0.30 * (bouncePivotPx - climaxPx),
                           b.close > bouncePivotPx {
                            let smt = !isBTC && hasSMT(isLong: true, t1: bars[cIdx].time, t2: bars[sIdx].time, btcBars: btcBars, btcIdxMap: btcIdxMap)
                            let env = evaluateEnvironment(
                                isLong: true, anchorPrice: secondPx, atTime: b.time, tier: box.tier,
                                atr: atr, emaBull: ema20[i] >= ema50[i], weeks: weeks, monthRanges: monthRanges,
                                trendlines: trendlines, btcBars: btcBars, btcIdxMap: btcIdxMap,
                                btcEma20: btcEma20, btcEma50: btcEma50, isBTC: isBTC, hasSMT: smt, isReversal: true, period: period
                            )
                            let score = PlaybookV7Score.make(
                                geometry: 44 + (smt ? 10 : 0),
                                environment: env.points,
                                reasons: ["急跌二探 MSB +44"] + (smt ? ["SMT +10"] : []) + env.reasons,
                                tags: (smt ? ["SMT"] : []) + env.tags
                            )
                            let outcome = resolveCausalOutcome(isLong: true, fromTime: b.time, entryPx: b.close, bars: bars, r1: r1, isLive: isLive)
                            let ann = PlaybookV7Annotation(
                                rangeKey: box.id, rangeTier: box.tier, isLiveRange: isLive,
                                kind: .m4a, isLong: true, stage: .active, badgeText: smt ? "M4-A SMT" : "M4-A",
                                originTime: bars[cIdx].time, originPrice: climaxPx, originLabel: "M4-A 清算底",
                                triggerTime: b.time, triggerPrice: b.close, triggerLabel: smt ? "M4-A SMT" : "M4-A",
                                msbStartTime: bars[bpIdx].time, msbEndTime: min(win.endTime, b.time + 3.0 * step),
                                msbPrice: bouncePivotPx, msbLabel: "MSB \(fmtPrice(bouncePivotPx, isBTC: isBTC))", msbDashed: false, is15mMSB: false,
                                zoneStartTime: bars[sIdx].time, zoneEndTime: min(win.endTime, b.time + 6.0 * step),
                                zoneLow: secondPx, zoneHigh: min(bouncePivotPx, secondPx + 0.85 * atr),
                                zoneLabel: "HL Demand", isDemandZone: true,
                                preSweepFVG: nil, displacementFVG: nil,
                                retestTime: bars[sIdx].time, retestPrice: secondPx, retestLabel: (smt ? "SMT HL " : "HL ") + fmtPrice(secondPx, isBTC: isBTC),
                                targetTime: outcome.pct >= 2.5 ? outcome.time : nil,
                                targetPrice: outcome.pct >= 2.5 ? outcome.price : nil,
                                targetLabel: outcome.pct >= 2.5 ? outcome.label : nil,
                                movePct: outcome.pct, outsideCloseCount: 0, isSlowOut: false,
                                isRecovery: false, isInvalidated: false, statusNote: nil, score: score
                            )
                            let radar: PlaybookV7LiveRadar? = isLive ? PlaybookV7LiveRadar(
                                rangeKey: box.id, timeframeLabel: period.label,
                                rangeSummary: "\(box.tier.label) · 急跌清算二探",
                                resonanceSummary: env.summary, kind: .m4a, stage: .active,
                                badgeText: smt ? "M4-A SMT多" : "M4-A 二探多",
                                headline: smt ? "SMT 龙头高底 · 已破 MSB 启动" : "动态波动清算二探高底 · 破 MSB",
                                triggerDetail: "确认收盘 \(fmtPrice(b.close, isBTC: isBTC)) · 高底 \(fmtPrice(secondPx, isBTC: isBTC))",
                                riskTargetDetail: "防守 \(fmtPrice(secondPx, isBTC: isBTC))",
                                warningNote: nil, score: score, isLong: true
                            ) : nil
                            out.append((88, ann, radar))
                            break
                        }
                    } else {
                        if b.high >= climaxPx {
                            climaxIdx = i; climaxPx = b.high
                            bouncePivotIdx = nil; secondIdx = nil
                            continue
                        }
                        if secondIdx == nil || b.high > secondPx {
                            secondIdx = i; secondPx = b.high
                        }
                        if let sIdx = secondIdx, i > sIdx,
                           secondPx >= bouncePivotPx + 0.30 * (climaxPx - bouncePivotPx),
                           b.close < bouncePivotPx {
                            let smt = !isBTC && hasSMT(isLong: false, t1: bars[cIdx].time, t2: bars[sIdx].time, btcBars: btcBars, btcIdxMap: btcIdxMap)
                            let env = evaluateEnvironment(
                                isLong: false, anchorPrice: secondPx, atTime: b.time, tier: box.tier,
                                atr: atr, emaBull: ema20[i] >= ema50[i], weeks: weeks, monthRanges: monthRanges,
                                trendlines: trendlines, btcBars: btcBars, btcIdxMap: btcIdxMap,
                                btcEma20: btcEma20, btcEma50: btcEma50, isBTC: isBTC, hasSMT: smt, isReversal: true, period: period
                            )
                            let score = PlaybookV7Score.make(
                                geometry: 44 + (smt ? 10 : 0),
                                environment: env.points,
                                reasons: ["急拉二探 MSB +44"] + (smt ? ["SMT +10"] : []) + env.reasons,
                                tags: (smt ? ["SMT"] : []) + env.tags
                            )
                            let outcome = resolveCausalOutcome(isLong: false, fromTime: b.time, entryPx: b.close, bars: bars, r1: r1, isLive: isLive)
                            let ann = PlaybookV7Annotation(
                                rangeKey: box.id, rangeTier: box.tier, isLiveRange: isLive,
                                kind: .m4c, isLong: false, stage: .active, badgeText: smt ? "M4-C SMT" : "M4-C",
                                originTime: bars[cIdx].time, originPrice: climaxPx, originLabel: "M4-C 清算顶",
                                triggerTime: b.time, triggerPrice: b.close, triggerLabel: smt ? "M4-C SMT" : "M4-C",
                                msbStartTime: bars[bpIdx].time, msbEndTime: min(win.endTime, b.time + 3.0 * step),
                                msbPrice: bouncePivotPx, msbLabel: "MSB \(fmtPrice(bouncePivotPx, isBTC: isBTC))", msbDashed: false, is15mMSB: false,
                                zoneStartTime: bars[sIdx].time, zoneEndTime: min(win.endTime, b.time + 6.0 * step),
                                zoneLow: max(bouncePivotPx, secondPx - 0.85 * atr), zoneHigh: secondPx,
                                zoneLabel: "LH Supply", isDemandZone: false,
                                preSweepFVG: nil, displacementFVG: nil,
                                retestTime: bars[sIdx].time, retestPrice: secondPx, retestLabel: (smt ? "SMT LH " : "LH ") + fmtPrice(secondPx, isBTC: isBTC),
                                targetTime: outcome.pct >= 2.5 ? outcome.time : nil,
                                targetPrice: outcome.pct >= 2.5 ? outcome.price : nil,
                                targetLabel: outcome.pct >= 2.5 ? outcome.label : nil,
                                movePct: outcome.pct, outsideCloseCount: 0, isSlowOut: false,
                                isRecovery: false, isInvalidated: false, statusNote: nil, score: score
                            )
                            let radar: PlaybookV7LiveRadar? = isLive ? PlaybookV7LiveRadar(
                                rangeKey: box.id, timeframeLabel: period.label,
                                rangeSummary: "\(box.tier.label) · 急拉清算二探",
                                resonanceSummary: env.summary, kind: .m4c, stage: .active,
                                badgeText: smt ? "M4-C SMT空" : "M4-C 二探空",
                                headline: smt ? "SMT 弱势低顶 · 已破 MSB 启动" : "动态波动清算二探低顶 · 破 MSB",
                                triggerDetail: "确认收盘 \(fmtPrice(b.close, isBTC: isBTC)) · 低顶 \(fmtPrice(secondPx, isBTC: isBTC))",
                                riskTargetDetail: "防守 \(fmtPrice(secondPx, isBTC: isBTC))",
                                warningNote: nil, score: score, isLong: false
                            ) : nil
                            out.append((88, ann, radar))
                            break
                        }
                    }
                }
            }
        }

        // Historical + live causal Leader Cloud divergence: M4-B (long) & M4-D (short)
        // Requires a genuine prior volatility-scaled flush/blowoff outside range bounds within the past 24 bars.
        func scanLeaderCloud(isLong: Bool) {
            let kind: PlaybookV7ModelKind = isLong ? .m4b : .m4d
            let scanStart = max(r0 + 1, 1)
            guard settings.isEnabled(kind), !isBTC, !btcBars.isEmpty, scanStart <= r1 else { return }

            for i in scanStart...r1 {
                let b = bars[i]
                let prev = bars[i - 1]
                guard let btcIdx = btcIdxMap[b.time],
                      btcIdx >= 0, btcIdx < btcBars.count, btcIdx < btcEma20.count, btcIdx < btcEma50.count else { continue }
                let cloudTop = max(ema20[i], ema50[i])
                let cloudBot = min(ema20[i], ema50[i])
                let prevTop = max(ema20[i - 1], ema50[i - 1])
                let prevBot = min(ema20[i - 1], ema50[i - 1])
                let atr = max(atrSeries[i], box.atrUnit, 1e-9)
                let baseClimaxPct = max(1.0, 3.5 * timeframeScale(for: period))
                let dynThresholdPct = max(baseClimaxPct, 4.0 * (atr / max(b.close, 1e-9) * 100.0))

                let lookStart = max(0, i - 24)
                let hadPriorClimax: Bool
                if isLong {
                    let loVal = (lookStart...i).map { bars[$0].low }.min() ?? b.low
                    let hiVal = (lookStart...i).map { bars[$0].high }.max() ?? b.high
                    let dropPct = (hiVal - loVal) / max(hiVal, 1e-9) * 100.0
                    hadPriorClimax = loVal < box.low && dropPct >= dynThresholdPct
                } else {
                    let loVal = (lookStart...i).map { bars[$0].low }.min() ?? b.low
                    let hiVal = (lookStart...i).map { bars[$0].high }.max() ?? b.high
                    let surgePct = (hiVal - loVal) / max(loVal, 1e-9) * 100.0
                    hadPriorClimax = hiVal > box.high && surgePct >= dynThresholdPct
                }
                guard hadPriorClimax else { continue }

                let triggered: Bool
                if isLong {
                    let btcWeak = btcEma20[btcIdx] < btcEma50[btcIdx] && btcBars[btcIdx].close < btcEma50[btcIdx]
                    triggered = btcWeak && prev.close <= prevTop && b.close > cloudTop + 0.25 * atr
                } else {
                    let btcStrong = btcEma20[btcIdx] > btcEma50[btcIdx] && btcBars[btcIdx].close > btcEma50[btcIdx]
                    triggered = btcStrong && prev.close >= prevBot && b.close < cloudBot - 0.25 * atr
                }
                guard triggered else { continue }

                let env = evaluateEnvironment(
                    isLong: isLong, anchorPrice: b.close, atTime: b.time, tier: box.tier,
                    atr: atr, emaBull: ema20[i] >= ema50[i], weeks: weeks, monthRanges: monthRanges,
                    trendlines: trendlines, btcBars: btcBars, btcIdxMap: btcIdxMap,
                    btcEma20: btcEma20, btcEma50: btcEma50, isBTC: isBTC, hasSMT: true, isReversal: false, period: period
                )
                let score = PlaybookV7Score.make(
                    geometry: 40,
                    environment: env.points,
                    reasons: ["龙头云带背离 +40"] + env.reasons,
                    tags: ["Leader"] + env.tags
                )
                let outcome = resolveCausalOutcome(isLong: isLong, fromTime: b.time, entryPx: b.close, bars: bars, r1: r1, isLive: isLive)
                let ann = PlaybookV7Annotation(
                    rangeKey: box.id, rangeTier: box.tier, isLiveRange: isLive,
                    kind: kind, isLong: isLong, stage: .active, badgeText: kind.rawValue,
                    originTime: b.time, originPrice: isLong ? cloudBot : cloudTop,
                    originLabel: kind.rawValue,
                    triggerTime: b.time, triggerPrice: b.close, triggerLabel: isLong ? "站云抢跑" : "破云领跌",
                    msbStartTime: bars[max(r0, i - 3)].time, msbEndTime: min(win.endTime, b.time + 3.0 * step),
                    msbPrice: isLong ? cloudTop : cloudBot, msbLabel: "Cloud \(fmtPrice(isLong ? cloudTop : cloudBot, isBTC: isBTC))",
                    msbDashed: false, is15mMSB: false,
                    zoneStartTime: nil, zoneEndTime: nil,
                    zoneLow: nil, zoneHigh: nil, zoneLabel: nil, isDemandZone: isLong,
                    preSweepFVG: nil, displacementFVG: nil,
                    retestTime: nil, retestPrice: nil, retestLabel: nil,
                    targetTime: outcome.pct >= minMovePct ? outcome.time : nil,
                    targetPrice: outcome.pct >= minMovePct ? outcome.price : nil,
                    targetLabel: outcome.pct >= minMovePct ? outcome.label : nil,
                    movePct: outcome.pct, outsideCloseCount: 0, isSlowOut: false,
                    isRecovery: false, isInvalidated: false, statusNote: nil, score: score
                )
                let radar: PlaybookV7LiveRadar? = isLive ? PlaybookV7LiveRadar(
                    rangeKey: box.id, timeframeLabel: period.label,
                    rangeSummary: "\(box.tier.label) · 龙头相对强弱背离",
                    resonanceSummary: env.summary, kind: kind, stage: .active,
                    badgeText: isLong ? "M4-B 抢跑多" : "M4-D 领跌空",
                    headline: isLong ? "BTC 水下弱势 · 本币清算后率先站云" : "BTC 强势云上 · 本币冲高后率先破云",
                    triggerDetail: "确认收盘 \(fmtPrice(b.close, isBTC: isBTC)) · 云带 \(fmtPrice(cloudBot, isBTC: isBTC))–\(fmtPrice(cloudTop, isBTC: isBTC))",
                    riskTargetDetail: "防守云带外沿",
                    warningNote: nil, score: score, isLong: isLong
                ) : nil
                out.append((78, ann, radar))
                break
            }
        }

        scanClimax(isLong: true)
        scanClimax(isLong: false)
        scanLeaderCloud(isLong: true)
        scanLeaderCloud(isLong: false)
        return out
    }

    // MARK: - Causal Sub-Primitives (15m MSB, Order Block, Dual FVG, Retests, Resonance)

    private static func resolveMSB(
        isLong: Bool,
        sweepIdx: Int,
        sweepTime: Double,
        sweepExtreme: Double,
        box: PlaybookV7Range,
        isRecovery: Bool,
        minPivotIdx: Int,
        bars: [Candle],
        isSH: [Bool],
        isSL: [Bool],
        m15Closed: [Candle],
        m15SH: [Bool],
        m15SL: [Bool],
        step: Double,
        use15m: Bool
    ) -> (time: Double, price: Double, is15m: Bool)? {
        let h1Swing = latestSwing(
            isSwing: isLong ? isSH : isSL,
            bars: bars,
            minP: minPivotIdx,
            maxP: sweepIdx - 2,
            excludeGeIdx: sweepIdx,
            wantMax: isLong
        )

        let h1IsStaleOrMisaligned: Bool = {
            guard let sw = h1Swing else { return true }
            if isLong {
                let pastMid = sw.price >= box.midpoint
                let wrongSide = isRecovery && sw.price < box.low
                return pastMid || wrongSide
            } else {
                let pastMid = sw.price <= box.midpoint
                let wrongSide = isRecovery && sw.price > box.high
                return pastMid || wrongSide
            }
        }()

        // Prefer causal 15m 2/2 micro-MSB when 1H MSB is stale, past midpoint, or misaligned with recovery bound.
        if use15m && step >= 3600.0 && m15Closed.count >= 10 && h1IsStaleOrMisaligned {
            let cutIdx = PlaybookModelV3Engine.firstIndex(atOrAfter: sweepTime + step, in: m15Closed)
            let scanHi = min(m15Closed.count - 1, cutIdx - 1)
            let scanLo = max(2, scanHi - 24)
            if scanHi >= scanLo + 2 {
                let swArr = isLong ? m15SH : m15SL
                for p in stride(from: scanHi - 2, through: scanLo, by: -1) {
                    guard p < swArr.count, swArr[p], m15Closed[p].time < sweepTime + step else { continue }
                    let px = isLong ? m15Closed[p].high : m15Closed[p].low
                    let validDir = isLong
                        ? (px > sweepExtreme && px < box.midpoint && (!isRecovery || px >= box.low * 0.995))
                        : (px < sweepExtreme && px > box.midpoint && (!isRecovery || px <= box.high * 1.005))
                    if validDir {
                        return (m15Closed[p].time, px, true)
                    }
                }
            }
        }

        if let sw = h1Swing, (isLong ? sw.price > sweepExtreme : sw.price < sweepExtreme) {
            return (bars[sw.idx].time, sw.price, false)
        }
        return nil
    }

    private static func latestSwing(
        isSwing: [Bool],
        bars: [Candle],
        minP: Int,
        maxP: Int,
        excludeGeIdx: Int,
        wantMax: Bool
    ) -> (idx: Int, price: Double)? {
        guard excludeGeIdx > 0, excludeGeIdx < bars.count else { return nil }
        let safeMin = max(0, minP)
        let hiP = min(maxP, excludeGeIdx - 1)
        var sw22: (idx: Int, price: Double)?
        if hiP >= safeMin {
            for p in stride(from: hiP, through: safeMin, by: -1) {
                if p < isSwing.count && isSwing[p] {
                    sw22 = (p, wantMax ? bars[p].high : bars[p].low)
                    break
                }
            }
        }
        let nearLo = max(max(1, safeMin), excludeGeIdx - 10)
        let nearHi = excludeGeIdx - 1
        let sweepRef = wantMax ? bars[excludeGeIdx].low : bars[excludeGeIdx].high
        if nearHi >= nearLo {
            for p in stride(from: nearHi, through: nearLo, by: -1) {
                guard p - 1 >= 0, p + 1 < bars.count else { continue }
                if let existing = sw22, p <= existing.idx { break }
                if wantMax {
                    let ph = bars[p].high
                    if ph >= bars[p - 1].high && ph > bars[p + 1].high && ph > sweepRef * 1.002 {
                        if sw22 == nil || ph < sw22!.price { return (p, ph) }
                    }
                } else {
                    let pl = bars[p].low
                    if pl <= bars[p - 1].low && pl < bars[p + 1].low && pl < sweepRef * 0.998 {
                        if sw22 == nil || pl > sw22!.price { return (p, pl) }
                    }
                }
            }
        }
        if let sw22 { return sw22 }
        let fbLo = max(safeMin, excludeGeIdx - 6)
        let fbHi = excludeGeIdx - 1
        guard fbHi >= fbLo else { return nil }
        var bestP = fbLo
        var bestV = wantMax ? bars[fbLo].high : bars[fbLo].low
        if fbLo < fbHi {
            for p in (fbLo + 1)...fbHi {
                let v = wantMax ? bars[p].high : bars[p].low
                if wantMax ? (v > bestV) : (v < bestV) { bestV = v; bestP = p }
            }
        }
        return (bestP, bestV)
    }

    /// Price-action Order Block: anchors to the last opposing candle body before/at the sweep,
    /// clamped to `[0.5*ATR, 2.2*ATR]` so zones stay true to price action without bloating.
    private static func findOrderBlockZone(
        isLong: Bool,
        sweepIdx: Int,
        sweepExtreme: Double,
        anchorBound: Double,
        atr: Double,
        bars: [Candle]
    ) -> (startTime: Double, low: Double, high: Double, fromCandle: Bool) {
        guard sweepIdx >= 0 && sweepIdx < bars.count else {
            return (bars.last?.time ?? 0, min(sweepExtreme, anchorBound), max(sweepExtreme, anchorBound), false)
        }
        let loSearch = max(0, sweepIdx - 4)
        let minThick = max(0.35 * atr, abs(anchorBound - sweepExtreme) * 0.25)
        let maxThick = max(minThick, 1.15 * atr)

        for k in stride(from: sweepIdx, through: loSearch, by: -1) {
            let c = bars[k]
            let opposing = isLong ? (c.close < c.open) : (c.close > c.open)
            if opposing {
                if isLong {
                    let zLo = min(sweepExtreme, c.low)
                    let rawHi = max(max(c.open, c.close), anchorBound)
                    let zHi = min(zLo + maxThick, max(rawHi, zLo + minThick))
                    return (c.time, zLo, zHi, true)
                } else {
                    let zHi = max(sweepExtreme, c.high)
                    let rawLo = min(min(c.open, c.close), anchorBound)
                    let zLo = max(zHi - maxThick, min(rawLo, zHi - minThick))
                    return (c.time, zLo, zHi, true)
                }
            }
        }
        if isLong {
            let zHi = min(sweepExtreme + maxThick, max(anchorBound, sweepExtreme + minThick))
            return (bars[sweepIdx].time, sweepExtreme, zHi, false)
        } else {
            let zLo = max(sweepExtreme - maxThick, min(anchorBound, sweepExtreme - minThick))
            return (bars[sweepIdx].time, zLo, sweepExtreme, false)
        }
    }

    private static func findFVG(
        bars: [Candle],
        step: Double,
        isBullish: Bool,
        from i0: Int,
        to i1: Int,
        endTime: Double,
        atr: Double,
        kind: PlaybookV7FVGKind
    ) -> PlaybookV7FVGBox? {
        let lo = max(1, i0)
        let hi = min(bars.count - 2, i1)
        guard hi >= lo else { return nil }
        let minGap = max(0.25 * atr, 1e-9)
        let maxSpan = 2.0 * step + 2.0
        var best: (start: Double, lo: Double, hi: Double, gap: Double)?

        for k in lo...hi {
            let dt = bars[k + 1].time - bars[k - 1].time
            guard dt > 0 && dt <= maxSpan else { continue }
            let mid = bars[k]
            let fLo: Double
            let fHi: Double
            if isBullish {
                guard mid.close > mid.open, bars[k + 1].low > bars[k - 1].high else { continue }
                fLo = bars[k - 1].high
                fHi = bars[k + 1].low
            } else {
                guard mid.close < mid.open, bars[k + 1].high < bars[k - 1].low else { continue }
                fLo = bars[k + 1].high
                fHi = bars[k - 1].low
            }
            let gap = fHi - fLo
            if gap >= minGap && (best == nil || gap > best!.gap) {
                best = (bars[k - 1].time, fLo, fHi, gap)
            }
        }
        guard let pick = best else { return nil }
        return PlaybookV7FVGBox(
            kind: kind,
            isBullish: isBullish,
            startTime: pick.start,
            endTime: max(pick.start + 3.0 * step, endTime),
            low: pick.lo,
            high: pick.hi
        )
    }

    private static func hasStabilizationRejection(
        isLong: Bool,
        sweepIdx: Int,
        r1: Int,
        bars: [Candle],
        m15Closed: [Candle],
        m15SH: [Bool],
        m15SL: [Bool],
        step: Double
    ) -> Bool {
        // 1) Main timeframe rejection wick / opposing close since sweep
        guard sweepIdx >= 0 && sweepIdx < bars.count && r1 < bars.count else { return false }
        if sweepIdx <= r1 {
            for k in sweepIdx...r1 {
                let b = bars[k]
                let body = abs(b.close - b.open)
                if isLong {
                    let lw = min(b.open, b.close) - b.low
                    if b.close > b.open && lw >= max(body * 0.8, (b.high - b.low) * 0.35) { return true }
                } else {
                    let uw = b.high - max(b.open, b.close)
                    if b.close < b.open && uw >= max(body * 0.8, (b.high - b.low) * 0.35) { return true }
                }
            }
        }
        // 2) Or causal 15m micro-MSB flip after sweep
        guard !m15Closed.isEmpty else { return false }
        let startT = bars[sweepIdx].time
        let sIdx = PlaybookModelV3Engine.firstIndex(atOrAfter: startT, in: m15Closed)
        guard sIdx + 3 < m15Closed.count else { return false }
        var refPivot: Double?
        let swArr = isLong ? m15SH : m15SL
        for k in sIdx..<m15Closed.count {
            let p = k - 2
            if p >= sIdx && p < swArr.count && swArr[p] {
                refPivot = isLong ? m15Closed[p].high : m15Closed[p].low
            }
            if let piv = refPivot {
                if isLong && m15Closed[k].close > piv { return true }
                if !isLong && m15Closed[k].close < piv { return true }
            }
        }
        return false
    }

    private static func scanM1Retest(
        isLong: Bool,
        confirmIdx: Int,
        confirmCloseSec: Double,
        obLow: Double,
        obHigh: Double,
        dispFVG: PlaybookV7FVGBox?,
        sweepExtreme: Double,
        box: PlaybookV7Range,
        winEnd: Double,
        bars: [Candle],
        r1: Int,
        m15Closed: [Candle],
        step: Double,
        windowHours: Int
    ) -> (triggered: (time: Double, price: Double, fromFVG: Bool)?, invalidated: String?) {
        let horizon = min(Double(max(4, windowHours)) * 3600.0, 48.0 * step)
        let deadline = min(winEnd, confirmCloseSec + horizon)
        let use15m = step >= 900.0 && step <= 14400.0 && !m15Closed.isEmpty
            && (m15Closed.first?.time ?? .infinity) <= confirmCloseSec + 900.0
            && (m15Closed.last?.time ?? 0) >= confirmCloseSec
        let series: [Candle] = use15m ? m15Closed : (confirmIdx < r1 ? Array(bars[(confirmIdx + 1)...r1]) : [])
        let bStep = use15m ? 900.0 : step

        var touchedOB = false
        var touchedFVG = false

        for b in series {
            if b.time < confirmCloseSec - 1.0 { continue }
            if b.time + bStep > deadline + 1.0 { break }
            if isLong {
                if b.high >= box.high { return (nil, "已达上沿") }
                if b.low <= sweepExtreme * 0.998 { return (nil, "破止损针尖") }
                if b.low <= obHigh { touchedOB = true }
                if let fvg = dispFVG, b.low <= fvg.high && b.high >= fvg.low { touchedFVG = true }
                if touchedOB && b.close > obLow && b.close > b.open && b.close < box.midpoint {
                    return ((b.time, b.close, false), nil)
                }
                if touchedFVG, let fvg = dispFVG, b.close > fvg.low && b.close > b.open && b.close < box.midpoint {
                    return ((b.time, b.close, true), nil)
                }
            } else {
                if b.low <= box.low { return (nil, "已达下沿") }
                if b.high >= sweepExtreme * 1.002 { return (nil, "破止损针尖") }
                if b.high >= obLow { touchedOB = true }
                if let fvg = dispFVG, b.high >= fvg.low && b.low <= fvg.high { touchedFVG = true }
                if touchedOB && b.close < obHigh && b.close < b.open && b.close > box.midpoint {
                    return ((b.time, b.close, false), nil)
                }
                if touchedFVG, let fvg = dispFVG, b.close < fvg.high && b.close < b.open && b.close > box.midpoint {
                    return ((b.time, b.close, true), nil)
                }
            }
        }
        let nowClose = bars[r1].time + step
        if nowClose >= deadline { return (nil, "回踩窗口过期") }
        return (nil, nil)
    }

    private static func scanM3HoldRetest(
        isLong: Bool,
        breakIdx: Int,
        breakCloseSec: Double,
        neckline: Double,
        atr: Double,
        bars: [Candle],
        r1: Int,
        m15Closed: [Candle],
        step: Double,
        winEnd: Double
    ) -> (held: (time: Double, price: Double)?, reclaimed: Bool) {
        let use15m = step >= 900.0 && step <= 14400.0 && !m15Closed.isEmpty
            && (m15Closed.first?.time ?? .infinity) <= breakCloseSec + 900.0
            && (m15Closed.last?.time ?? 0) >= breakCloseSec
        let series: [Candle] = use15m ? m15Closed : (breakIdx < r1 ? Array(bars[(breakIdx + 1)...r1]) : [])
        let bStep = use15m ? 900.0 : step
        var touchedHoldBand = false

        for b in series {
            if b.time < breakCloseSec - 1.0 { continue }
            if b.time + bStep > winEnd + 1.0 { break }
            if isLong {
                if b.close < neckline { return (nil, true) }
                if b.low <= neckline + 0.55 * atr { touchedHoldBand = true }
                if touchedHoldBand && b.close > neckline && b.close > b.open {
                    return ((b.time, b.close), false)
                }
            } else {
                if b.close > neckline { return (nil, true) }
                if b.high >= neckline - 0.55 * atr { touchedHoldBand = true }
                if touchedHoldBand && b.close < neckline && b.close < b.open {
                    return ((b.time, b.close), false)
                }
            }
        }
        return (nil, false)
    }

    // MARK: - Environment Resonance & Dual-Axis Scoring

    private static func activeMacroAnchor(
        at time: Double,
        period: CandlePeriod,
        weeks: [V19WeekRange],
        monthRanges: [MonthFirstWeekRange]
    ) -> MacroAnchor? {
        if period.seconds >= CandlePeriod.h8.seconds {
            if let mo = monthRanges.last(where: { $0.isValid && $0.readyMs / 1000.0 <= time }) {
                return MacroAnchor(label: "月锚", high: mo.high, low: mo.low, mid: (mo.high + mo.low) * 0.5, upper1618: mo.upper, lower1618: mo.lower)
            }
        }
        if let wk = weeks.last(where: { $0.readyTime <= time && time <= $0.expiresTime + 1.0 }) {
            return MacroAnchor(label: "周一", high: wk.high, low: wk.low, mid: (wk.high + wk.low) * 0.5, upper1618: wk.upper1618, lower1618: wk.lower1618)
        }
        return nil
    }

    private static func evaluateEnvironment(
        isLong: Bool,
        anchorPrice: Double,
        atTime: Double,
        tier: PlaybookV7RangeTier,
        atr: Double,
        emaBull: Bool,
        weeks: [V19WeekRange],
        monthRanges: [MonthFirstWeekRange],
        trendlines: [V19TrendlineRec],
        btcBars: [Candle],
        btcIdxMap: [Double: Int],
        btcEma20: [Double],
        btcEma50: [Double],
        isBTC: Bool,
        hasSMT: Bool,
        isReversal: Bool,
        period: CandlePeriod
    ) -> (points: Int, reasons: [String], tags: [String], summary: String) {
        var pts = 0
        var reasons: [String] = []
        var tags: [String] = []
        var macroSummary = "无大锚参考"

        if tier == .main {
            pts += 5
            reasons.append("主区间 +5")
        } else {
            pts -= 5
            reasons.append("子区间 -5")
            tags.append("子区间")
        }

        if let macro = activeMacroAnchor(at: atTime, period: period, weeks: weeks, monthRanges: monthRanges) {
            let tol = max(0.60 * atr, anchorPrice * 0.008)
            let keyLevels = [macro.high, macro.low, macro.upper1618, macro.lower1618]
            let hitsLevel = keyLevels.contains { abs(anchorPrice - $0) <= tol }
            if hitsLevel {
                pts += 15
                reasons.append("\(macro.label)共振 +15")
                tags.append("\(macro.label)共振")
                macroSummary = "与\(macro.label)关键位共振"
            } else {
                let alignedZone = isLong ? (anchorPrice <= macro.mid) : (anchorPrice >= macro.mid)
                if isReversal && !alignedZone && tier == .sub {
                    pts -= 12
                    reasons.append("逆\(macro.label)中段 -12")
                    tags.append("逆大锚")
                    macroSummary = "逆\(macro.label)位置"
                } else {
                    pts += 5
                    reasons.append("顺\(macro.label)半区 +5")
                    macroSummary = "\(macro.label) \(fmtPrice(macro.low, isBTC: isBTC))–\(fmtPrice(macro.high, isBTC: isBTC))"
                }
            }
        }

        // 4H Trendline or Cloud alignment
        let hasTL = trendlines.contains { tl in
            guard tl.bornTime <= atTime && atTime <= tl.endTime + 24 * 3600.0 else { return false }
            let tlp = tl.price(at: atTime)
            guard tlp.isFinite, tlp > 0 else { return false }
            return abs(anchorPrice - tlp) <= max(0.75 * atr, anchorPrice * 0.009)
        }
        if hasTL {
            pts += 10
            reasons.append("TL4H +10")
            tags.append("TL4H")
        } else if emaBull == isLong {
            pts += 6
            reasons.append("顺云带 +6")
        }

        // BTC direction / SMT alignment
        if hasSMT {
            pts += 10
            reasons.append("SMT +10")
        } else if !isBTC, let bIdx = btcIdxMap[atTime], bIdx < btcEma20.count, bIdx < btcEma50.count {
            let btcBull = btcEma20[bIdx] >= btcEma50[bIdx]
            if btcBull == isLong {
                pts += 8
                reasons.append("BTC同向 +8")
                tags.append("BTC顺向")
            }
        } else if isBTC {
            pts += 6
            reasons.append("BTC主标 +6")
        }

        return (min(40, max(0, pts)), reasons, tags, macroSummary)
    }

    private static func scoreM1(
        isSlowOut: Bool,
        hasOB: Bool,
        hasDispFVG: Bool,
        hasPreFVG: Bool,
        hasRetest: Bool,
        is15mMSB: Bool,
        swept1618: Bool,
        riskRatio: Double,
        env: (points: Int, reasons: [String], tags: [String], summary: String)
    ) -> PlaybookV7Score {
        var g = 20
        var reasons = ["基础结构 +20"]
        var tags: [String] = []
        if isSlowOut {
            g -= 10
            reasons.append("慢扫整理 -10")
            tags.append("SlowOut")
        } else {
            g += 12
            reasons.append("快扫收回 +12")
        }
        if hasOB { g += 8; reasons.append("OB +8") }
        if hasDispFVG { g += 8; reasons.append("DispFVG +8"); tags.append("Disp-FVG") }
        if hasPreFVG { g += 5; reasons.append("PreFVG +5"); tags.append("Pre-FVG") }
        if hasRetest { g += 7; reasons.append("回踩拒收 +7") }
        if is15mMSB { tags.append("15m-MSB") }
        if swept1618 { g += 5; reasons.append("±1.618 +5"); tags.append("1.618") }
        if riskRatio >= 0.003 && riskRatio <= 0.08 {
            g += 5
            reasons.append("风控合理 +5")
        }
        return PlaybookV7Score.make(geometry: g, environment: env.points, reasons: reasons + env.reasons, tags: tags + env.tags)
    }

    // MARK: - Helpers

    private static func classifyM1Kind(
        isLong: Bool,
        swept1618: Bool,
        sweepIdx: Int,
        r0: Int,
        bars: [Candle],
        ema20: [Double],
        ema50: [Double],
        box: PlaybookV7Range,
        isRecovery: Bool
    ) -> PlaybookV7ModelKind {
        if isRecovery || swept1618 { return isLong ? .m1c : .m1d }
        let startTrendBull = r0 < ema20.count && r0 < ema50.count && ema20[r0] > ema50[r0]
        if isLong {
            var visitedUpper = false
            var stayedBelowHi = true
            if sweepIdx > r0 {
                for k in r0..<sweepIdx {
                    if bars[k].high > box.high { stayedBelowHi = false }
                    if bars[k].high > box.midpoint { visitedUpper = true }
                }
            }
            return (startTrendBull || (visitedUpper && stayedBelowHi)) ? .m1a : .m1c
        } else {
            var visitedLower = false
            var stayedAboveLo = true
            if sweepIdx > r0 {
                for k in r0..<sweepIdx {
                    if bars[k].low < box.low { stayedAboveLo = false }
                    if bars[k].low < box.midpoint { visitedLower = true }
                }
            }
            return (!startTrendBull || (visitedLower && stayedAboveLo)) ? .m1b : .m1d
        }
    }

    private static func hasSMT(
        isLong: Bool,
        t1: Double,
        t2: Double,
        btcBars: [Candle],
        btcIdxMap: [Double: Int]
    ) -> Bool {
        guard !btcBars.isEmpty else { return false }
        func extremeAround(_ t: Double) -> Double? {
            if let idx = btcIdxMap[t] {
                let lo = max(0, idx - 2)
                let hi = min(btcBars.count - 1, idx + 2)
                return isLong ? (lo...hi).map { btcBars[$0].low }.min() : (lo...hi).map { btcBars[$0].high }.max()
            }
            let near = btcBars.filter { abs($0.time - t) <= 3 * 3600.0 }
            return isLong ? near.map(\.low).min() : near.map(\.high).max()
        }
        guard let b1 = extremeAround(t1), let b2 = extremeAround(t2), b1 > 0 else { return false }
        return isLong ? (b2 <= b1 * 1.0015) : (b2 >= b1 * 0.9985)
    }

    private static func resolveCausalOutcome(
        isLong: Bool,
        fromTime: Double,
        entryPx: Double,
        bars: [Candle],
        r1: Int,
        isLive: Bool
    ) -> (time: Double, price: Double, pct: Double, label: String) {
        let startI = min(r1, PlaybookModelV3Engine.firstIndex(atOrAfter: fromTime, in: bars))
        var bestI = startI
        var bestP = isLong ? bars[bestI].high : bars[bestI].low
        if startI < r1 {
            for k in (startI + 1)...r1 {
                if isLong {
                    if bars[k].high > bestP { bestP = bars[k].high; bestI = k }
                } else {
                    if bars[k].low < bestP { bestP = bars[k].low; bestI = k }
                }
            }
        }
        let pct = isLong
            ? max(0, (bestP - entryPx) / max(entryPx, 1e-9) * 100.0)
            : max(0, (entryPx - bestP) / max(entryPx, 1e-9) * 100.0)
        let sign = isLong ? "+" : "-"
        if isLive && bestI == r1 {
            return (bars[r1].time, bars[r1].close, pct, String(format: "%@%.1f%%", sign, pct))
        }
        return (bars[bestI].time, bestP, pct, String(format: "波幅 %@%.1f%%", sign, pct))
    }

    private static func buildIdleRadar(
        latestConfirmed: PlaybookV7Range?,
        provisional: PlaybookV7Range?,
        nowTime: Double,
        nowClose: Double,
        end: Double,
        emaBull: Bool,
        period: CandlePeriod,
        weeks: [V19WeekRange],
        monthRanges: [MonthFirstWeekRange],
        isBTC: Bool,
        settings: PlaybookV7Settings
    ) -> PlaybookV7LiveRadar {
        let macro = activeMacroAnchor(at: nowTime, period: period, weeks: weeks, monthRanges: monthRanges)
        let resText = macro.map { "\($0.label) \(fmtPrice($0.low, isBTC: isBTC))–\(fmtPrice($0.high, isBTC: isBTC))" } ?? "无大锚"
        if let active = latestConfirmed, active.isActive(at: end) {
            return PlaybookV7LiveRadar(
                rangeKey: active.id,
                timeframeLabel: period.label,
                rangeSummary: "\(active.tier.label) · 有效\(active.fastConfirmed ? "（快确认）" : "")",
                resonanceSummary: resText,
                kind: .none,
                stage: .flat,
                badgeText: "\(active.tier.label)震荡",
                headline: "\(active.tier.label)内运行 · \(period.label) \(emaBull ? "绿云" : "红云")",
                triggerDetail: "针尖 \(fmtPrice(active.low, isBTC: isBTC))–\(fmtPrice(active.high, isBTC: isBTC)) · 实体 \(fmtPrice(active.bodyLow, isBTC: isBTC))–\(fmtPrice(active.bodyHigh, isBTC: isBTC))",
                riskTargetDetail: "监控 \(settings.enabledSummary)",
                warningNote: nil,
                score: nil,
                isLong: nil
            )
        }
        if let prov = provisional {
            return PlaybookV7LiveRadar(
                rangeKey: prov.id,
                timeframeLabel: period.label,
                rangeSummary: "试探区间 · 酝酿确认中",
                resonanceSummary: resText,
                kind: .none,
                stage: .flat,
                badgeText: "试探区间",
                headline: "已形成初始摆点 · 等待边界复测确认",
                triggerDetail: "试探上下沿 \(fmtPrice(prov.low, isBTC: isBTC))–\(fmtPrice(prov.high, isBTC: isBTC))",
                riskTargetDetail: "当前收盘 \(fmtPrice(nowClose, isBTC: isBTC)) · \(settings.enabledSummary)",
                warningNote: nil,
                score: nil,
                isLong: nil
            )
        }
        return PlaybookV7LiveRadar(
            rangeKey: "v7-wait",
            timeframeLabel: period.label,
            rangeSummary: settings.curatedEdgeOnly
                ? (period.seconds < CandlePeriod.h1.seconds
                    ? "精选狙击待命 · 盯 1H箱体边/周一 + 顺1H云带"
                    : "精选波段待命 · 盯 TL4H-L3 与 ±1.618 反转")
                : (latestConfirmed != nil ? "原区间已失效 · 等待新结构" : "等待结构摆点"),
            resonanceSummary: resText,
            kind: .none,
            stage: .flat,
            badgeText: settings.curatedEdgeOnly ? "精选监控中" : "等待新区间",
            headline: settings.curatedEdgeOnly
                ? "\(period.label) 无高赔率机会 · 耐心空仓等待"
                : "\(period.label) 趋势展开中 · 等待首个结构区间",
            triggerDetail: "当前收盘 \(fmtPrice(nowClose, isBTC: isBTC)) · \(emaBull ? "多头绿云" : "空头红云")",
            riskTargetDetail: "监控 \(settings.enabledSummary)",
            warningNote: nil,
            score: nil,
            isLong: nil
        )
    }

    // MARK: - Empirically Validated Opportunity #1: TL4H-L3 (Box-Free 4H Resistance Break + 1H Green Cloud + BTC 4H Green Cloud)

    private static func evaluateTL4HL3(
        bars: [Candle],
        atrSeries: [Double],
        ema20: [Double],
        ema50: [Double],
        trendlines: [V19TrendlineRec],
        btcH1Bars: [Candle],
        btcH4Bars: [Candle],
        weeks: [V19WeekRange],
        monthRanges: [MonthFirstWeekRange],
        isBTC: Bool,
        period: CandlePeriod,
        end: Double
    ) -> [(priority: Int, ann: PlaybookV7Annotation, radar: PlaybookV7LiveRadar?)] {
        let resLines = trendlines.filter { !$0.isSupport }.sorted { $0.bornTime < $1.bornTime }
        guard !resLines.isEmpty, bars.count >= 20 else { return [] }
        let step = period.seconds
        let minMovePct = minSignificantMovePct(for: period)

        // Build strictly causal BTC 4H closed EMA20 > EMA50 map (prefer native 2y+ BTC 4H bars, merge 1H tail).
        let btc4hBullByBucket = buildBtc4hBullByBucket(btcH1Bars: btcH1Bars, btcH4Bars: btcH4Bars)
        // Strict empirical discipline: without BTC 4H benchmark, never fire unfiltered breaks.
        guard !btc4hBullByBucket.isEmpty else { return [] }

        var out: [(priority: Int, ann: PlaybookV7Annotation, radar: PlaybookV7LiveRadar?)] = []
        var usedLineIDs: Set<String> = []
        var lastTriggerIdx = -100

        for i in 12..<bars.count {
            guard i - lastTriggerIdx >= 12 else { continue }
            let b = bars[i]
            let prev = bars[i - 1]
            guard ema20[i] >= ema50[i] else { continue } //本币绿云
            let bk4h = Int64(floor(b.time / 14400.0)) * 14400
            guard btc4hBullByBucket[bk4h] == true else { continue } // BTC 4H 绿云

            let atr = max(atrSeries[i], 1e-9)
            // Check all active descending 4H resistance lines (newest first) so a newer un-broken line never hides a broken primary line
            let eligible = resLines.filter { tl in
                !usedLineIDs.contains(tl.id)
                    && tl.bornTime <= b.time
                    && b.time <= max(tl.endTime, tl.bTime + 240.0 * 3600.0) + 24.0 * 3600.0
            }.reversed()
            var matched: (tl: V19TrendlineRec, lpNow: Double)?
            for tl in eligible {
                let lpPrev = tl.price(at: prev.time)
                let lpNow = tl.price(at: b.time)
                guard lpPrev.isFinite, lpNow.isFinite, lpNow > 0 else { continue }
                if prev.close <= lpPrev && b.close > lpNow + 0.15 * atr {
                    matched = (tl, lpNow)
                    break
                }
            }
            guard let hit = matched else { continue }
            let tl = hit.tl
            let lpNow = hit.lpNow

            usedLineIDs.insert(tl.id)
            let entry = b.close
            let swingLo = (max(0, i - 12)...i).map { bars[$0].low }.min() ?? b.low
            let sl = swingLo - 0.15 * atr
            let risk = entry - sl
            let riskPct = risk / max(entry, 1e-9)
            guard riskPct >= 0.008 && riskPct <= 0.080 else { continue }

            lastTriggerIdx = i
            let t2R = entry + 2.0 * risk
            let t3R = entry + 3.0 * risk
            let trackEnd = min(bars.count - 1, i + 72)
            let isRecentLive = (bars.count - 1 - i) <= 12
            let outcome = resolveCausalOutcome(isLong: true, fromTime: b.time, entryPx: entry, bars: bars, r1: trackEnd, isLive: isRecentLive)
            let sc = PlaybookV7Score.make(geometry: 0, environment: 0, reasons: [], tags: ["TL4H首破", "1H绿云", "BTC4H绿云"])

            let ann = PlaybookV7Annotation(
                rangeKey: "tl4h-\(tl.id)",
                rangeTier: .main,
                isLiveRange: isRecentLive,
                kind: .tl4hBreak,
                isLong: true,
                stage: .active,
                badgeText: "TL4H-L3 多",
                originTime: b.time,
                originPrice: lpNow,
                originLabel: "TL4H-L3 多",
                triggerTime: b.time,
                triggerPrice: entry,
                triggerLabel: "TL4H-L3 多",
                msbStartTime: max(tl.bornTime, b.time - 4.0 * step),
                msbEndTime: min(end, b.time + 4.0 * step),
                msbPrice: lpNow,
                msbLabel: "4H线 " + fmtPrice(lpNow, isBTC: isBTC),
                msbDashed: false,
                is15mMSB: false,
                zoneStartTime: nil,
                zoneEndTime: nil,
                zoneLow: nil,
                zoneHigh: nil,
                zoneLabel: nil,
                isDemandZone: true,
                preSweepFVG: nil,
                displacementFVG: nil,
                retestTime: nil,
                retestPrice: nil,
                retestLabel: nil,
                targetTime: outcome.pct >= minMovePct ? outcome.time : nil,
                targetPrice: outcome.pct >= minMovePct ? outcome.price : nil,
                targetLabel: outcome.pct >= minMovePct ? outcome.label : nil,
                movePct: outcome.pct,
                outsideCloseCount: 0,
                isSlowOut: false,
                isRecovery: false,
                isInvalidated: false,
                statusNote: nil,
                score: sc,
                entryPrice: entry,
                stopLossPrice: sl,
                target2RPrice: t2R,
                target3RPrice: t3R,
                isValidatedEdge: true
            )
            let radar: PlaybookV7LiveRadar? = isRecentLive ? PlaybookV7LiveRadar(
                rangeKey: ann.rangeKey,
                timeframeLabel: period.label,
                rangeSummary: "实证精选 #1 · 脱离箱体趋势启动",
                resonanceSummary: "本币绿云 · BTC 4H 绿云共振",
                kind: .tl4hBreak,
                stage: .active,
                badgeText: "TL4H-L3 多",
                headline: "4H 下降压力线首破 · 顺势主升启动",
                triggerDetail: "入场参考 \(fmtPrice(entry, isBTC: isBTC)) · 突破线 \(fmtPrice(lpNow, isBTC: isBTC))",
                riskTargetDetail: String(format: "SL %@ (-%.2f%%) · 2R %@ / 3R %@",
                                         fmtPrice(sl, isBTC: isBTC), riskPct * 100.0,
                                         fmtPrice(t2R, isBTC: isBTC), fmtPrice(t3R, isBTC: isBTC)),
                warningNote: nil,
                score: sc,
                isLong: true
            ) : nil
            out.append((115, ann, radar))
        }
        return out
    }

    // MARK: - Empirically Validated Opportunity #2: Stretch-MR (High-WR 1H Extreme EMA20 + RSI Mean Reversion)

    /// 51-symbol x 404d VectorBT audit (5bp/side taker fee, open[t+1] fill, SL-first):
    /// - Long: prev close < EMA20 - 3.0*ATR & RSI(14) < 25 + bull reversal bar (close > open & close > prev close)
    /// - Short: prev close > EMA20 + 3.5*ATR & RSI(14) > 78 + bear reversal bar (close < open & close < prev close)
    /// - Combined: 1.0R 55.4% WR (+0.045R net, t=+5.67), 1.5R 47.4% WR (+0.077R net, t=+5.01), 2.0R (+0.102R net, t=+5.14)
    /// - Bear-regime Short (BTC 4H red cloud): 2.0R +0.180R net (IS +0.138R / OOS +0.232R)
    private static func evaluateStretchMR(
        bars: [Candle],
        atrSeries: [Double],
        ema20: [Double],
        btcH1Bars: [Candle],
        btcH4Bars: [Candle],
        isBTC: Bool,
        period: CandlePeriod,
        end: Double
    ) -> [(priority: Int, ann: PlaybookV7Annotation, radar: PlaybookV7LiveRadar?)] {
        guard bars.count >= 52 else { return [] }
        let rsi = computeRSI(bars, period: 14)
        let btc4hBullByBucket = buildBtc4hBullByBucket(btcH1Bars: btcH1Bars, btcH4Bars: btcH4Bars)
        let minMovePct = minSignificantMovePct(for: period)
        var out: [(priority: Int, ann: PlaybookV7Annotation, radar: PlaybookV7LiveRadar?)] = []
        var lastLongIdx = -100
        var lastShortIdx = -100

        for i in 50..<bars.count {
            let b = bars[i]
            let prev = bars[i - 1]
            let atr = max(atrSeries[i], 1e-9)
            let prevAtr = max(atrSeries[i - 1], 1e-9)
            let isRecentLive = (bars.count - 1 - i) <= 12

            // Long Stretch-MR (hardened after day-cluster audit: SL >= 1.5%, exclude |24h| > 20% crash coins)
            let chg24hAbs: Double = {
                let refIdx = max(0, i - 24)
                let refC = bars[refIdx].close
                return refC > 0 ? abs(b.close / refC - 1.0) : 0
            }()
            guard chg24hAbs <= 0.20 else { continue }

            if i - lastLongIdx >= 12,
               prev.close < ema20[i - 1] - 3.0 * prevAtr,
               rsi[i - 1] < 25.0,
               b.close > b.open,
               b.close > prev.close {
                let entry = b.close
                let sl = min(b.low, prev.low) - 0.25 * atr
                let risk = entry - sl
                let riskPct = risk / max(entry, 1e-9)
                if riskPct >= 0.015 && riskPct <= 0.060 {
                    lastLongIdx = i
                    let t1R = entry + 1.0 * risk
                    let t2R = entry + 2.0 * risk
                    let trackEnd = min(bars.count - 1, i + 48)
                    let outcome = resolveCausalOutcome(isLong: true, fromTime: b.time, entryPx: entry, bars: bars, r1: trackEnd, isLive: isRecentLive)
                    let sc = PlaybookV7Score.make(geometry: 0, environment: 0, reasons: [], tags: ["EMA20<-3ATR", "RSI<25", "1R 55%胜率"])
                    let ann = PlaybookV7Annotation(
                        rangeKey: "mr-lo-\(Int64(b.time))",
                        rangeTier: .main,
                        isLiveRange: isRecentLive,
                        kind: .stretchMR,
                        isLong: true,
                        stage: .active,
                        badgeText: "Stretch-MR 多",
                        originTime: prev.time,
                        originPrice: min(b.low, prev.low),
                        originLabel: "Stretch-MR 多",
                        triggerTime: b.time,
                        triggerPrice: entry,
                        triggerLabel: "Stretch-MR 多",
                        msbStartTime: nil, msbEndTime: nil, msbPrice: nil, msbLabel: nil, msbDashed: false, is15mMSB: false,
                        zoneStartTime: nil, zoneEndTime: nil, zoneLow: nil, zoneHigh: nil, zoneLabel: nil, isDemandZone: true,
                        preSweepFVG: nil, displacementFVG: nil,
                        retestTime: nil, retestPrice: nil, retestLabel: nil,
                        targetTime: outcome.pct >= minMovePct ? outcome.time : nil,
                        targetPrice: outcome.pct >= minMovePct ? outcome.price : nil,
                        targetLabel: outcome.pct >= minMovePct ? outcome.label : nil,
                        movePct: outcome.pct,
                        outsideCloseCount: 0, isSlowOut: false, isRecovery: false, isInvalidated: false, statusNote: nil,
                        score: sc,
                        entryPrice: entry,
                        stopLossPrice: sl,
                        target1RPrice: t1R,
                        target2RPrice: t2R,
                        target3RPrice: nil,
                        isValidatedEdge: true
                    )
                    let radar: PlaybookV7LiveRadar? = isRecentLive ? PlaybookV7LiveRadar(
                        rangeKey: ann.rangeKey,
                        timeframeLabel: period.label,
                        rangeSummary: "实证精选 · 超跌均值回归 (1R 55%)",
                        resonanceSummary: String(format: "RSI %.0f · 偏离EMA20>3ATR", rsi[i - 1]),
                        kind: .stretchMR,
                        stage: .active,
                        badgeText: "Stretch-MR 多",
                        headline: "极端恐慌超跌止跌 · 高胜率均值回归多",
                        triggerDetail: "入场参考 \(fmtPrice(entry, isBTC: isBTC)) · 阳包止跌确认",
                        riskTargetDetail: String(format: "SL %@ (-%.2f%%) · 1R保本 %@ · 2R %@",
                                                 fmtPrice(sl, isBTC: isBTC), riskPct * 100.0,
                                                 fmtPrice(t1R, isBTC: isBTC), fmtPrice(t2R, isBTC: isBTC)),
                        warningNote: "到 1R 建议减半并推保本，余仓看 1.5R–2R",
                        score: sc,
                        isLong: true
                    ) : nil
                    out.append((112, ann, radar))
                }
            }

            // Short Stretch-MR (tagged with bear-regime resonance when BTC 4H cloud is red)
            if i - lastShortIdx >= 12,
               prev.close > ema20[i - 1] + 3.5 * prevAtr,
               rsi[i - 1] > 78.0,
               b.close < b.open,
               b.close < prev.close {
                let entry = b.close
                let sl = max(b.high, prev.high) + 0.25 * atr
                let risk = sl - entry
                let riskPct = risk / max(entry, 1e-9)
                if riskPct >= 0.015 && riskPct <= 0.060 {
                    lastShortIdx = i
                    let t1R = entry - 1.0 * risk
                    let t2R = entry - 2.0 * risk
                    let bk4h = Int64(floor(b.time / 14400.0)) * 14400
                    let btcBear = (btc4hBullByBucket[bk4h] == false)
                    let trackEnd = min(bars.count - 1, i + 48)
                    let outcome = resolveCausalOutcome(isLong: false, fromTime: b.time, entryPx: entry, bars: bars, r1: trackEnd, isLive: isRecentLive)
                    let labelText = btcBear ? "Stretch-MR 空·熊市" : "Stretch-MR 空"
                    let tags = btcBear
                        ? ["EMA20>+3.5ATR", "RSI>78", "BTC4H红云共振"]
                        : ["EMA20>+3.5ATR", "RSI>78", "1R 55%胜率"]
                    let sc = PlaybookV7Score.make(geometry: 0, environment: 0, reasons: [], tags: tags)
                    let ann = PlaybookV7Annotation(
                        rangeKey: "mr-hi-\(Int64(b.time))",
                        rangeTier: .main,
                        isLiveRange: isRecentLive,
                        kind: .stretchMR,
                        isLong: false,
                        stage: .active,
                        badgeText: labelText,
                        originTime: prev.time,
                        originPrice: max(b.high, prev.high),
                        originLabel: labelText,
                        triggerTime: b.time,
                        triggerPrice: entry,
                        triggerLabel: labelText,
                        msbStartTime: nil, msbEndTime: nil, msbPrice: nil, msbLabel: nil, msbDashed: false, is15mMSB: false,
                        zoneStartTime: nil, zoneEndTime: nil, zoneLow: nil, zoneHigh: nil, zoneLabel: nil, isDemandZone: false,
                        preSweepFVG: nil, displacementFVG: nil,
                        retestTime: nil, retestPrice: nil, retestLabel: nil,
                        targetTime: outcome.pct >= minMovePct ? outcome.time : nil,
                        targetPrice: outcome.pct >= minMovePct ? outcome.price : nil,
                        targetLabel: outcome.pct >= minMovePct ? outcome.label : nil,
                        movePct: outcome.pct,
                        outsideCloseCount: 0, isSlowOut: false, isRecovery: false, isInvalidated: false, statusNote: nil,
                        score: sc,
                        entryPrice: entry,
                        stopLossPrice: sl,
                        target1RPrice: t1R,
                        target2RPrice: t2R,
                        target3RPrice: nil,
                        isValidatedEdge: true
                    )
                    let radar: PlaybookV7LiveRadar? = isRecentLive ? PlaybookV7LiveRadar(
                        rangeKey: ann.rangeKey,
                        timeframeLabel: period.label,
                        rangeSummary: btcBear
                            ? "实证精选 · 熊市共振空 (2R +0.18R)"
                            : "实证精选 · 超买均值回归 (1R 55%)",
                        resonanceSummary: String(format: "RSI %.0f · 偏离>3.5ATR%@", rsi[i - 1], btcBear ? " · BTC红云" : ""),
                        kind: .stretchMR,
                        stage: .active,
                        badgeText: labelText,
                        headline: btcBear ? "熊市急拉诱多滞涨 · 共振回归空" : "极端超买滞涨回落 · 高胜率均值回归空",
                        triggerDetail: "入场参考 \(fmtPrice(entry, isBTC: isBTC)) · 阴线滞涨确认",
                        riskTargetDetail: String(format: "SL %@ (-%.2f%%) · 1R保本 %@ · 2R %@",
                                                 fmtPrice(sl, isBTC: isBTC), riskPct * 100.0,
                                                 fmtPrice(t1R, isBTC: isBTC), fmtPrice(t2R, isBTC: isBTC)),
                        warningNote: "到 1R 建议减半并推保本，余仓看 1.5R–2R",
                        score: sc,
                        isLong: false
                    ) : nil
                    out.append((btcBear ? 116 : 112, ann, radar))
                }
            }
        }
        return out
    }

    private static func buildBtc4hBullByBucket(btcH1Bars: [Candle], btcH4Bars: [Candle]) -> [Int64: Bool] {
        var byBucket: [Int64: Double] = [:]
        for b in btcH4Bars {
            let bk = Int64(floor(b.time / 14400.0)) * 14400
            byBucket[bk] = b.close
        }
        if !btcH1Bars.isEmpty {
            var curBucket: Int64 = -1
            var lastC = 0.0
            for b in btcH1Bars {
                let bk = Int64(floor(b.time / 14400.0)) * 14400
                if bk != curBucket {
                    if curBucket >= 0 && byBucket[curBucket] == nil { byBucket[curBucket] = lastC }
                    curBucket = bk
                }
                lastC = b.close
            }
            if curBucket >= 0 && byBucket[curBucket] == nil { byBucket[curBucket] = lastC }
        }
        let bucketClose = byBucket.sorted { $0.key < $1.key }.map { (bucket: $0.key, close: $0.value) }
        guard bucketClose.count >= 12 else { return [:] }
        let dummy = bucketClose.map { Candle(time: Double($0.bucket), open: $0.close, high: $0.close, low: $0.close, close: $0.close, volume: 0, confirmed: true) }
        let (e20, e50) = computeEMA20_50(dummy)
        var map: [Int64: Bool] = [:]
        for k in 1..<bucketClose.count {
            map[bucketClose[k].bucket] = e20[k - 1] > e50[k - 1]
        }
        if let last = bucketClose.last {
            map[last.bucket + 14400] = e20[bucketClose.count - 1] > e50[bucketClose.count - 1]
        }
        return map
    }

    private static func computeRSI(_ bars: [Candle], period: Int = 14) -> [Double] {
        let n = bars.count
        guard n > 0 else { return [] }
        var out = Array(repeating: 50.0, count: n)
        let alpha = 1.0 / Double(max(1, period))
        var avgG = 0.0
        var avgL = 0.0
        for i in 1..<n {
            let d = bars[i].close - bars[i - 1].close
            let g = d > 0 ? d : 0.0
            let l = d < 0 ? -d : 0.0
            avgG = alpha * g + (1.0 - alpha) * avgG
            avgL = alpha * l + (1.0 - alpha) * avgL
            let rs = avgG / max(avgL, 1e-12)
            out[i] = 100.0 - 100.0 / (1.0 + rs)
        }
        return out
    }

    // MARK: - Empirically Validated Opportunity #3: HTF-Sniper (1H Box / NY Monday + With 1H Cloud + 5m/15m Sweep-MSB)

    private static func evaluateHTFSniper(
        bars: [Candle],
        atrSeries: [Double],
        isSH: [Bool],
        isSL: [Bool],
        h1Closed: [Candle],
        htfRanges: [PlaybookV7Range],
        weeks: [V19WeekRange],
        isBTC: Bool,
        period: CandlePeriod,
        end: Double
    ) -> [(priority: Int, ann: PlaybookV7Annotation, radar: PlaybookV7LiveRadar?)] {
        guard h1Closed.count >= 52, bars.count >= 30 else { return [] }
        let step = period.seconds
        let minMovePct = minSignificantMovePct(for: period)
        let (h1E20, h1E50) = computeEMA20_50(h1Closed)
        let confirmedH1 = htfRanges.filter { $0.phase != .provisional }

        // Precompute latest strictly causal 2/2 micro-SH and micro-SL visible at each LTF bar `i`
        var lastSH = Array(repeating: Double.nan, count: bars.count)
        var lastSL = Array(repeating: Double.nan, count: bars.count)
        var curSH = Double.nan
        var curSL = Double.nan
        for i in bars.indices {
            let p = i - 2
            if p >= 2 {
                if isSH[p] { curSH = bars[p].high }
                if isSL[p] { curSL = bars[p].low }
            }
            lastSH[i] = curSH
            lastSL[i] = curSL
        }

        var out: [(priority: Int, ann: PlaybookV7Annotation, radar: PlaybookV7LiveRadar?)] = []
        var h1Ptr = 0

        struct SweepState {
            var active = false
            var ext = 0.0
            var sweepIdx = -1
            var level = 0.0
            var levelLabel = ""
            var msb = Double.nan
            var cooldownUntil = -100
        }
        var loState = SweepState()
        var hiState = SweepState()

        for i in 12..<bars.count {
            let b = bars[i]
            // Advance strictly causal 1H pointer to latest CLOSED 1H bar at bar `i` open (`h1.time + 3600 <= b.time`)
            while h1Ptr + 1 < h1Closed.count && h1Closed[h1Ptr + 1].time + 3600.0 <= b.time + 1.0 {
                h1Ptr += 1
            }
            guard h1Ptr >= 50, h1Closed[h1Ptr].time + 3600.0 <= b.time + 1.0 else { continue }
            let h1Bull = h1E20[h1Ptr] > h1E50[h1Ptr]
            let h1Bear = h1E20[h1Ptr] < h1E50[h1Ptr]
            let atr = max(atrSeries[i], 1e-9)

            // Gather active causal HTF support & resistance levels at `b.time`
            var supLevels: [(Double, String)] = []
            var resLevels: [(Double, String)] = []
            if let activeH1 = confirmedH1.last(where: { $0.isActive(at: b.time) }) {
                supLevels.append((activeH1.low, "1H低"))
                resLevels.append((activeH1.high, "1H高"))
            }
            if let wk = weeks.last(where: { $0.readyTime <= b.time && b.time < $0.expiresTime }) {
                supLevels.append((wk.low, "MonL"))
                resLevels.append((wk.high, "MonH"))
            }

            // Long Sniper: strictly with 1H green cloud at HTF support (1H Box Low / MonL)
            if h1Bull && i >= loState.cooldownUntil {
                for (lvl, lbl) in supLevels {
                    if b.low < lvl && b.close > lvl - 1.5 * atr && (b.open >= lvl || b.high >= lvl) {
                        if !loState.active || b.low < loState.ext {
                            loState.active = true
                            loState.ext = b.low
                            loState.sweepIdx = i
                            loState.level = lvl
                            loState.levelLabel = lbl
                            loState.msb = lastSH[i].isFinite ? lastSH[i] : (lvl + 1.5 * atr)
                        }
                    }
                }
                if loState.active {
                    if i - loState.sweepIdx > 18 || b.close < loState.ext {
                        loState.active = false
                    } else if i > loState.sweepIdx && b.close > loState.level && loState.msb.isFinite && b.close > loState.msb {
                        let entry = b.close
                        let sl = loState.ext - 0.20 * atr
                        let risk = entry - sl
                        let riskPct = risk / max(entry, 1e-9)
                        // Strict empirical fee-survival risk floor: >= 0.30% and <= 2.50%
                        if riskPct >= 0.0030 && riskPct <= 0.0250 {
                            let t2R = entry + 2.0 * risk
                            let t3R = entry + 3.0 * risk
                            let trackEnd = min(bars.count - 1, i + 48)
                            let isRecentLive = (bars.count - 1 - i) <= 12
                            let outcome = resolveCausalOutcome(isLong: true, fromTime: b.time, entryPx: entry, bars: bars, r1: trackEnd, isLive: isRecentLive)
                            let sc = PlaybookV7Score.make(geometry: 0, environment: 0, reasons: [], tags: [loState.levelLabel, "顺1H绿云", "\(period.label) MSB"])
                            let ann = PlaybookV7Annotation(
                                rangeKey: "htf-lo-\(Int64(bars[loState.sweepIdx].time))",
                                rangeTier: .main,
                                isLiveRange: isRecentLive,
                                kind: .htfSniper,
                                isLong: true,
                                stage: .active,
                                badgeText: "狙击多·\(loState.levelLabel)",
                                originTime: bars[loState.sweepIdx].time,
                                originPrice: loState.ext,
                                originLabel: "狙击多 · \(loState.levelLabel)",
                                triggerTime: b.time,
                                triggerPrice: entry,
                                triggerLabel: "狙击多 · \(loState.levelLabel)",
                                msbStartTime: bars[loState.sweepIdx].time,
                                msbEndTime: min(end, b.time + 4.0 * step),
                                msbPrice: loState.msb,
                                msbLabel: "MSB " + fmtPrice(loState.msb, isBTC: isBTC),
                                msbDashed: false,
                                is15mMSB: false,
                                zoneStartTime: nil, zoneEndTime: nil, zoneLow: nil, zoneHigh: nil, zoneLabel: nil, isDemandZone: true,
                                preSweepFVG: nil, displacementFVG: nil,
                                retestTime: nil, retestPrice: nil, retestLabel: nil,
                                targetTime: outcome.pct >= minMovePct ? outcome.time : nil,
                                targetPrice: outcome.pct >= minMovePct ? outcome.price : nil,
                                targetLabel: outcome.pct >= minMovePct ? outcome.label : nil,
                                movePct: outcome.pct,
                                outsideCloseCount: 0, isSlowOut: false, isRecovery: false, isInvalidated: false, statusNote: nil,
                                score: sc,
                                entryPrice: entry,
                                stopLossPrice: sl,
                                target2RPrice: t2R,
                                target3RPrice: t3R,
                                isValidatedEdge: true
                            )
                            let radar: PlaybookV7LiveRadar? = isRecentLive ? PlaybookV7LiveRadar(
                                rangeKey: ann.rangeKey,
                                timeframeLabel: period.label,
                                rangeSummary: "实证精选 · 大锚位顺势狙击 (\(loState.levelLabel) \(fmtPrice(loState.level, isBTC: isBTC)))",
                                resonanceSummary: "顺 1H 绿云 · \(period.label) 扫低收回破 MSB",
                                kind: .htfSniper,
                                stage: .active,
                                badgeText: "狙击多·\(loState.levelLabel)",
                                headline: "大支撑位扫损收回 · 多头狙击触发",
                                triggerDetail: "入场参考 \(fmtPrice(entry, isBTC: isBTC)) · 破 MSB \(fmtPrice(loState.msb, isBTC: isBTC))",
                                riskTargetDetail: String(format: "SL %@ (-%.2f%%) · 2R %@ / 3R %@",
                                                         fmtPrice(sl, isBTC: isBTC), riskPct * 100.0,
                                                         fmtPrice(t2R, isBTC: isBTC), fmtPrice(t3R, isBTC: isBTC)),
                                warningNote: "建议止盈/回踩优先限价单降费",
                                score: sc,
                                isLong: true
                            ) : nil
                            out.append((118, ann, radar))
                        }
                        loState.active = false
                        loState.cooldownUntil = i + 24
                    }
                }
            } else if !h1Bull {
                loState.active = false
            }

            // Short Sniper: strictly with 1H red cloud at HTF resistance (1H Box High / MonH)
            if h1Bear && i >= hiState.cooldownUntil {
                for (lvl, lbl) in resLevels {
                    if b.high > lvl && b.close < lvl + 1.5 * atr && (b.open <= lvl || b.low <= lvl) {
                        if !hiState.active || b.high > hiState.ext {
                            hiState.active = true
                            hiState.ext = b.high
                            hiState.sweepIdx = i
                            hiState.level = lvl
                            hiState.levelLabel = lbl
                            hiState.msb = lastSL[i].isFinite ? lastSL[i] : (lvl - 1.5 * atr)
                        }
                    }
                }
                if hiState.active {
                    if i - hiState.sweepIdx > 18 || b.close > hiState.ext {
                        hiState.active = false
                    } else if i > hiState.sweepIdx && b.close < hiState.level && hiState.msb.isFinite && b.close < hiState.msb {
                        let entry = b.close
                        let sl = hiState.ext + 0.20 * atr
                        let risk = sl - entry
                        let riskPct = risk / max(entry, 1e-9)
                        if riskPct >= 0.0030 && riskPct <= 0.0250 {
                            let t2R = entry - 2.0 * risk
                            let t3R = entry - 3.0 * risk
                            let trackEnd = min(bars.count - 1, i + 48)
                            let isRecentLive = (bars.count - 1 - i) <= 12
                            let outcome = resolveCausalOutcome(isLong: false, fromTime: b.time, entryPx: entry, bars: bars, r1: trackEnd, isLive: isRecentLive)
                            let sc = PlaybookV7Score.make(geometry: 0, environment: 0, reasons: [], tags: [hiState.levelLabel, "顺1H红云", "\(period.label) MSB"])
                            let ann = PlaybookV7Annotation(
                                rangeKey: "htf-hi-\(Int64(bars[hiState.sweepIdx].time))",
                                rangeTier: .main,
                                isLiveRange: isRecentLive,
                                kind: .htfSniper,
                                isLong: false,
                                stage: .active,
                                badgeText: "狙击空·\(hiState.levelLabel)",
                                originTime: bars[hiState.sweepIdx].time,
                                originPrice: hiState.ext,
                                originLabel: "狙击空 · \(hiState.levelLabel)",
                                triggerTime: b.time,
                                triggerPrice: entry,
                                triggerLabel: "狙击空 · \(hiState.levelLabel)",
                                msbStartTime: bars[hiState.sweepIdx].time,
                                msbEndTime: min(end, b.time + 4.0 * step),
                                msbPrice: hiState.msb,
                                msbLabel: "MSB " + fmtPrice(hiState.msb, isBTC: isBTC),
                                msbDashed: false,
                                is15mMSB: false,
                                zoneStartTime: nil, zoneEndTime: nil, zoneLow: nil, zoneHigh: nil, zoneLabel: nil, isDemandZone: false,
                                preSweepFVG: nil, displacementFVG: nil,
                                retestTime: nil, retestPrice: nil, retestLabel: nil,
                                targetTime: outcome.pct >= minMovePct ? outcome.time : nil,
                                targetPrice: outcome.pct >= minMovePct ? outcome.price : nil,
                                targetLabel: outcome.pct >= minMovePct ? outcome.label : nil,
                                movePct: outcome.pct,
                                outsideCloseCount: 0, isSlowOut: false, isRecovery: false, isInvalidated: false, statusNote: nil,
                                score: sc,
                                entryPrice: entry,
                                stopLossPrice: sl,
                                target2RPrice: t2R,
                                target3RPrice: t3R,
                                isValidatedEdge: true
                            )
                            let radar: PlaybookV7LiveRadar? = isRecentLive ? PlaybookV7LiveRadar(
                                rangeKey: ann.rangeKey,
                                timeframeLabel: period.label,
                                rangeSummary: "实证精选 · 大锚位顺势狙击 (\(hiState.levelLabel) \(fmtPrice(hiState.level, isBTC: isBTC)))",
                                resonanceSummary: "顺 1H 红云 · \(period.label) 扫高收回破 MSB",
                                kind: .htfSniper,
                                stage: .active,
                                badgeText: "狙击空·\(hiState.levelLabel)",
                                headline: "大阻力位扫损收回 · 空头狙击触发",
                                triggerDetail: "入场参考 \(fmtPrice(entry, isBTC: isBTC)) · 破 MSB \(fmtPrice(hiState.msb, isBTC: isBTC))",
                                riskTargetDetail: String(format: "SL %@ (-%.2f%%) · 2R %@ / 3R %@",
                                                         fmtPrice(sl, isBTC: isBTC), riskPct * 100.0,
                                                         fmtPrice(t2R, isBTC: isBTC), fmtPrice(t3R, isBTC: isBTC)),
                                warningNote: "建议止盈/回踩优先限价单降费",
                                score: sc,
                                isLong: false
                            ) : nil
                            out.append((118, ann, radar))
                        }
                        hiState.active = false
                        hiState.cooldownUntil = i + 24
                    }
                }
            } else if !h1Bear {
                hiState.active = false
            }
        }

        // Emit live watching radar if currently sitting inside an active HTF sweep awaiting MSB break
        let lastIdx = bars.count - 1
        for (isLong, st) in [(true, loState), (false, hiState)] where st.active && st.sweepIdx >= 0 && st.msb.isFinite {
            let sc = PlaybookV7Score.make(geometry: 0, environment: 0, reasons: [], tags: [st.levelLabel, isLong ? "顺1H绿云" : "顺1H红云", "待破MSB"])
            let ann = PlaybookV7Annotation(
                rangeKey: "htf-watch-\(isLong ? "lo" : "hi")-\(Int64(bars[st.sweepIdx].time))",
                rangeTier: .main, isLiveRange: true, kind: .htfSniper, isLong: isLong, stage: .watching,
                badgeText: isLong ? "狙击多监控" : "狙击空监控",
                originTime: bars[st.sweepIdx].time, originPrice: st.ext,
                originLabel: (isLong ? "狙击多监控 · " : "狙击空监控 · ") + st.levelLabel,
                triggerTime: nil, triggerPrice: nil, triggerLabel: nil,
                msbStartTime: bars[st.sweepIdx].time, msbEndTime: bars[lastIdx].time + 8.0 * step,
                msbPrice: st.msb, msbLabel: "待破 MSB " + fmtPrice(st.msb, isBTC: isBTC),
                msbDashed: true, is15mMSB: false,
                zoneStartTime: nil, zoneEndTime: nil, zoneLow: nil, zoneHigh: nil, zoneLabel: nil, isDemandZone: isLong,
                preSweepFVG: nil, displacementFVG: nil, retestTime: nil, retestPrice: nil, retestLabel: nil,
                targetTime: nil, targetPrice: nil, targetLabel: nil, movePct: 0,
                outsideCloseCount: 0, isSlowOut: false, isRecovery: false, isInvalidated: false, statusNote: nil,
                score: sc, isValidatedEdge: true
            )
            let radar = PlaybookV7LiveRadar(
                rangeKey: ann.rangeKey, timeframeLabel: period.label,
                rangeSummary: "实证精选 · 大锚位狙击 (\(st.levelLabel) \(fmtPrice(st.level, isBTC: isBTC)))",
                resonanceSummary: isLong ? "顺 1H 绿云 · 已扫大支撑" : "顺 1H 红云 · 已扫大阻力",
                kind: .htfSniper, stage: .watching,
                badgeText: isLong ? "狙击多 监控中" : "狙击空 监控中",
                headline: "已扫 \(st.levelLabel) · 等待 \(period.label) 收盘破 MSB",
                triggerDetail: "待破 MSB \(fmtPrice(st.msb, isBTC: isBTC))",
                riskTargetDetail: "预设防守极值 \(fmtPrice(st.ext, isBTC: isBTC))",
                warningNote: "尚未破 MSB · 禁止提前左侧抢跑",
                score: sc, isLong: isLong
            )
            out.append((95, ann, radar))
        }

        return out
    }

    private static func timeframeScale(for period: CandlePeriod) -> Double {
        min(1.6, max(0.28, sqrt(period.seconds / 3600.0)))
    }

    private static func minSignificantMovePct(for period: CandlePeriod) -> Double {
        max(0.65, 2.5 * timeframeScale(for: period))
    }

    private static func computeEMA20_50(_ bars: [Candle]) -> ([Double], [Double]) {
        let n = bars.count
        guard n > 0 else { return ([], []) }
        var e20 = Array(repeating: 0.0, count: n)
        var e50 = Array(repeating: 0.0, count: n)
        let k20 = 2.0 / 21.0
        let k50 = 2.0 / 51.0
        e20[0] = bars[0].close
        e50[0] = bars[0].close
        for i in 1..<n {
            let c = bars[i].close
            e20[i] = c * k20 + e20[i - 1] * (1.0 - k20)
            e50[i] = c * k50 + e50[i - 1] * (1.0 - k50)
        }
        return (e20, e50)
    }

    static func fmtPrice(_ p: Double, isBTC: Bool) -> String {
        if isBTC { return String(format: "%.1fk", p / 1000.0) }
        if p >= 1000 { return String(format: "%.2f", p) }
        if p >= 10 { return String(format: "%.2f", p) }
        if p >= 1 { return String(format: "%.3f", p) }
        if p >= 0.01 { return String(format: "%.4f", p) }
        return String(format: "%.6f", p)
    }
}

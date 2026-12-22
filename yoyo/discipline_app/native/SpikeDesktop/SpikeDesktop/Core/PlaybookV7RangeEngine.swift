import Foundation

/// Strictly causal V7 structure range engine:
/// - Provisional -> Confirmed -> Broken three-phase lifecycle
/// - Fast single-bar rejection confirmation (eliminates flank=2 lag) with 2/2 pivot fallback
/// - Preserves confirmation-bar boundary sweeps so M1 never misses the first reversal leg
/// - Dual Wick + Body boundaries and Main vs Sub scale classification
/// - ATR-scaled invalidation to distinguish true acceptance from minor boundary noise
enum PlaybookV7RangeEngine {
    static let atrLength = 14
    static let flank = 2
    static let maxSeedWaitBars = 96

    /// Per-timeframe calibrated parameters for the causal horizontal swing-box engine.
    struct SwingProfile {
        let flank: Int
        let atrLength: Int
        let minSpanAtr: Double
        let minSpanPct: Double
        let minFormBars: Int
        let maxFormBars: Int
        let alignTolFrac: Double
        let minRejectFrac: Double
    }

    static func swingProfile(for period: CandlePeriod) -> SwingProfile {
        switch period {
        case .m1:
            return SwingProfile(flank: 5, atrLength: 24, minSpanAtr: 3.8, minSpanPct: 0.25, minFormBars: 20, maxFormBars: 120, alignTolFrac: 0.22, minRejectFrac: 0.20)
        case .m3:
            return SwingProfile(flank: 4, atrLength: 20, minSpanAtr: 3.6, minSpanPct: 0.42, minFormBars: 16, maxFormBars: 100, alignTolFrac: 0.22, minRejectFrac: 0.20)
        case .m5:
            return SwingProfile(flank: 4, atrLength: 20, minSpanAtr: 3.5, minSpanPct: 0.60, minFormBars: 16, maxFormBars: 96, alignTolFrac: 0.22, minRejectFrac: 0.20)
        case .m15:
            return SwingProfile(flank: 3, atrLength: 16, minSpanAtr: 3.2, minSpanPct: 0.90, minFormBars: 12, maxFormBars: 72, alignTolFrac: 0.22, minRejectFrac: 0.20)
        case .m30:
            return SwingProfile(flank: 3, atrLength: 14, minSpanAtr: 3.0, minSpanPct: 1.25, minFormBars: 10, maxFormBars: 72, alignTolFrac: 0.22, minRejectFrac: 0.20)
        case .h1:
            return SwingProfile(flank: 3, atrLength: 14, minSpanAtr: 2.8, minSpanPct: 1.80, minFormBars: 10, maxFormBars: 72, alignTolFrac: 0.22, minRejectFrac: 0.20)
        case .h2:
            return SwingProfile(flank: 3, atrLength: 14, minSpanAtr: 2.8, minSpanPct: 2.20, minFormBars: 10, maxFormBars: 72, alignTolFrac: 0.22, minRejectFrac: 0.20)
        case .h4:
            return SwingProfile(flank: 3, atrLength: 14, minSpanAtr: 2.6, minSpanPct: 3.00, minFormBars: 8, maxFormBars: 60, alignTolFrac: 0.24, minRejectFrac: 0.18)
        case .h8, .h12, .d1, .w1:
            return SwingProfile(flank: 2, atrLength: 14, minSpanAtr: 2.5, minSpanPct: 4.00, minFormBars: 8, maxFormBars: 60, alignTolFrac: 0.25, minRejectFrac: 0.18)
        }
    }

    private struct RawSeed {
        let highIndex: Int
        let lowIndex: Int
        let highTime: Double
        let high: Double
        let lowTime: Double
        let low: Double
        let bodyHigh: Double
        let bodyLow: Double
        let seedReadyIndex: Int
        let seedReadyTime: Double
        let unit: Double
        var midpoint: Double { low + (high - low) * 0.5 }
        var upper1618: Double { high + 0.618 * (high - low) }
        var lower1618: Double { low - 0.618 * (high - low) }
    }

    private struct Leg {
        let firstIndex: Int
        let first: Candle
        let fromLow: Bool
        let unit: Double
        var extremeIndex: Int?
        var extreme: Candle?
        var pivotIndex: Int?
        var pivot: Candle?

        func tip(_ bar: Candle) -> Double { fromLow ? bar.high : -bar.low }
        func shoulder(_ bar: Candle) -> Double {
            fromLow ? max(bar.open, bar.close) : -min(bar.open, bar.close)
        }

        mutating func advance(_ bars: [Candle], at i: Int, seconds: Double) -> RawSeed? {
            let bar = bars[i]
            if tip(bar) >= (extreme.map(tip) ?? -.infinity) {
                extreme = bar
                extremeIndex = i
                pivot = nil
                pivotIndex = nil
            }
            let p = i - flank
            guard p >= flank else { return nil }
            let turn = bars[p]
            guard turn.time > first.time, let peak = extreme else { return nil }

            if turn.time == peak.time || tip(turn) >= shoulder(peak) {
                let price = tip(turn)
                if (p - flank..<p).allSatisfy({ tip(bars[$0]) <= price }),
                   (p + 1...i).allSatisfy({ tip(bars[$0]) < price }) {
                    pivot = turn
                    pivotIndex = p
                }
            }
            guard let pivot, let pIdx = pivotIndex,
                  tip(pivot) - (fromLow ? first.low : -first.high) >= 2.0 * unit,
                  tip(pivot) - (fromLow ? bar.close : -bar.close) >= unit else { return nil }

            let hIdx = fromLow ? pIdx : firstIndex
            let lIdx = fromLow ? firstIndex : pIdx
            let h = bars[hIdx]
            let l = bars[lIdx]
            guard h.high > l.low, l.low > 0 else { return nil }

            let mid = l.low + (h.high - l.low) * 0.5
            let loSpanIdx = min(hIdx, lIdx)
            var bHi = max(max(h.open, h.close), mid)
            var bLo = min(min(l.open, l.close), mid)
            for k in loSpanIdx...i {
                let top = max(bars[k].open, bars[k].close)
                let bot = min(bars[k].open, bars[k].close)
                if top <= h.high { bHi = max(bHi, top) }
                if bot >= l.low { bLo = min(bLo, bot) }
            }
            // Clamp body bounds cleanly inside the box so a single outlier wick never collapses the body band.
            bHi = min(h.high, max(bHi, mid + (h.high - mid) * 0.35))
            bLo = max(l.low, min(bLo, mid - (mid - l.low) * 0.35))

            return RawSeed(
                highIndex: hIdx,
                lowIndex: lIdx,
                highTime: h.time,
                high: h.high,
                lowTime: l.time,
                low: l.low,
                bodyHigh: bHi,
                bodyLow: bLo,
                seedReadyIndex: i,
                seedReadyTime: bar.time + seconds,
                unit: unit
            )
        }
    }

    private struct PendingCandidate {
        let seed: RawSeed
        let lowerInside: Double
        let upperInside: Double
        var seekLow: Bool
        var fastSeenUpper: Bool
        var fastSeenLower: Bool
        var pivotSeenUpper: Bool
        var pivotSeenLower: Bool
        var firstRetestTime: Double?
        var firstRetestWasLow: Bool = false
        var lastProbeLowTime: Double?
        var lastProbeLowPrice: Double?
        var lastProbeHighTime: Double?
        var lastProbeHighPrice: Double?

        init(seed: RawSeed, bars: [Candle], start: Int, last: Int) {
            self.seed = seed
            let h = seed.highIndex
            let l = seed.lowIndex
            let highBar = bars[h]
            let lowBar = bars[l]
            var lower = min(min(lowBar.open, lowBar.close), seed.midpoint)
            var upper = max(max(highBar.open, highBar.close), seed.midpoint)
            let lStart = max(start, l - flank), lEnd = min(last, l + flank)
            if lStart <= lEnd {
                for j in lStart...lEnd where j != l && bars[j].low > seed.low {
                    lower = min(lower, bars[j].low)
                }
            }
            let hStart = max(start, h - flank), hEnd = min(last, h + flank)
            if hStart <= hEnd {
                for j in hStart...hEnd where j != h && bars[j].high < seed.high {
                    upper = max(upper, bars[j].high)
                }
            }
            lowerInside = lower
            upperInside = upper
            seekLow = l < h
            let formStart = min(max(l, h), last)
            let formation = bars[formStart...last]
            let up = formation.contains { $0.close > seed.midpoint }
            let dn = formation.contains { $0.close < seed.midpoint }
            fastSeenUpper = up
            fastSeenLower = dn
            pivotSeenUpper = up
            pivotSeenLower = dn
        }

        mutating func observe(
            _ bars: [Candle],
            at i: Int,
            step: Double,
            atr: Double,
            settings: PlaybookV7Settings
        ) -> PlaybookV7Range? {
            let bar = bars[i]
            let now = bar.time + step
            let mode = settings.confirmationMode

            // Track recent intrabar boundary sweeps strictly causally so a fast rejection
            // on the next bar knows the exact sweep extreme.
            if bar.low < seed.low {
                if lastProbeLowPrice == nil || bar.low < lastProbeLowPrice! {
                    lastProbeLowPrice = bar.low
                    lastProbeLowTime = bar.time
                }
            } else if bar.close > seed.midpoint {
                lastProbeLowPrice = nil
                lastProbeLowTime = nil
            }
            if bar.high > seed.high {
                if lastProbeHighPrice == nil || bar.high > lastProbeHighPrice! {
                    lastProbeHighPrice = bar.high
                    lastProbeHighTime = bar.time
                }
            } else if bar.close < seed.midpoint {
                lastProbeHighPrice = nil
                lastProbeHighTime = nil
            }

            // Channel A: Fast single-bar rejection confirmation (avoids flank=2 lag).
            if settings.enableFastRejectConfirm, bar.time >= seed.seedReadyTime {
                let touchedLow = bar.low <= lowerInside
                let touchedHigh = bar.high >= upperInside
                let crossed = touchedLow ? fastSeenUpper : fastSeenLower

                if touchedLow != touchedHigh, crossed,
                   bar.close > seed.low, bar.close < seed.high,
                   mode == .singleSide || touchedLow == seekLow {
                    let span = max(seed.high - seed.low, 1e-9)
                    let minRejDepth = max(0.50 * atr, 0.22 * span)
                    let bodyConfirm: Bool
                    if touchedLow {
                        let rejDepth = bar.close - seed.low
                        let lowerWick = min(bar.open, bar.close) - bar.low
                        let body = abs(bar.close - bar.open)
                        bodyConfirm = bar.close > lowerInside
                            && (bar.close > bar.open || lowerWick >= max(body, 0.35 * atr))
                            && rejDepth >= minRejDepth
                    } else {
                        let rejDepth = seed.high - bar.close
                        let upperWick = bar.high - max(bar.open, bar.close)
                        let body = abs(bar.close - bar.open)
                        bodyConfirm = bar.close < upperInside
                            && (bar.close < bar.open || upperWick >= max(body, 0.35 * atr))
                            && rejDepth >= minRejDepth
                    }

                    if bodyConfirm {
                        if mode == .singleSide || firstRetestTime != nil {
                            let sweep = makeInitialSweep(
                                touchedLow: touchedLow,
                                bar: bar,
                                preserve: settings.preserveConfirmationSweep
                            )
                            return buildConfirmedRange(
                                confirmIdx: i,
                                now: now,
                                atr: atr,
                                fastConfirmed: true,
                                retestTime: bar.time,
                                touchedLow: touchedLow,
                                initialSweep: sweep,
                                settings: settings
                            )
                        }
                        firstRetestTime = bar.time
                        firstRetestWasLow = touchedLow
                        seekLow.toggle()
                        fastSeenUpper = bar.close > seed.midpoint
                        fastSeenLower = bar.close < seed.midpoint
                        pivotSeenUpper = fastSeenUpper
                        pivotSeenLower = fastSeenLower
                        return nil
                    }
                }
            }
            fastSeenUpper = fastSeenUpper || bar.close > seed.midpoint
            fastSeenLower = fastSeenLower || bar.close < seed.midpoint

            // Channel B: Classic 2/2 causal pivot confirmation fallback.
            let p = i - flank
            guard p >= flank else { return nil }
            let turn = bars[p]
            let close = bar.close
            if turn.time >= seed.seedReadyTime {
                let touchedLow = turn.low <= lowerInside
                let touchedHigh = turn.high >= upperInside
                let crossed = touchedLow ? pivotSeenUpper : pivotSeenLower
                pivotSeenUpper = pivotSeenUpper || turn.close > seed.midpoint
                pivotSeenLower = pivotSeenLower || turn.close < seed.midpoint

                if crossed, close > seed.low, close < seed.high, touchedLow != touchedHigh,
                   mode == .singleSide || touchedLow == seekLow {
                    let span = max(seed.high - seed.low, 1e-9)
                    let validPivot: Bool
                    if touchedLow {
                        validPivot = close > lowerInside
                            && (close - seed.low) >= 0.15 * span
                            && (p - flank..<p).allSatisfy({ bars[$0].low >= turn.low })
                            && (p + 1...i).allSatisfy({ bars[$0].low > turn.low })
                    } else {
                        validPivot = close < upperInside
                            && (seed.high - close) >= 0.15 * span
                            && (p - flank..<p).allSatisfy({ bars[$0].high <= turn.high })
                            && (p + 1...i).allSatisfy({ bars[$0].high < turn.high })
                    }
                    if validPivot {
                        if mode == .singleSide || firstRetestTime != nil {
                            let sweep: PlaybookV7InitialSweep? = {
                                guard settings.preserveConfirmationSweep else { return nil }
                                if touchedLow && turn.low < seed.low {
                                    return PlaybookV7InitialSweep(
                                        isLong: true,
                                        sweepTime: turn.time,
                                        sweepPrice: turn.low,
                                        swept1618: turn.low < seed.lower1618
                                    )
                                }
                                if touchedHigh && turn.high > seed.high {
                                    return PlaybookV7InitialSweep(
                                        isLong: false,
                                        sweepTime: turn.time,
                                        sweepPrice: turn.high,
                                        swept1618: turn.high > seed.upper1618
                                    )
                                }
                                return nil
                            }()
                            return buildConfirmedRange(
                                confirmIdx: i,
                                now: now,
                                atr: atr,
                                fastConfirmed: false,
                                retestTime: turn.time,
                                touchedLow: touchedLow,
                                initialSweep: sweep,
                                settings: settings
                            )
                        }
                        firstRetestTime = turn.time
                        firstRetestWasLow = touchedLow
                        seekLow.toggle()
                        pivotSeenUpper = turn.close > seed.midpoint
                        pivotSeenLower = turn.close < seed.midpoint
                        fastSeenUpper = bar.close > seed.midpoint
                        fastSeenLower = bar.close < seed.midpoint
                        return nil
                    }
                }
            }
            return nil
        }

        private func makeInitialSweep(
            touchedLow: Bool,
            bar: Candle,
            preserve: Bool
        ) -> PlaybookV7InitialSweep? {
            guard preserve else { return nil }
            if touchedLow {
                let sweepPx = min(bar.low, lastProbeLowPrice ?? bar.low)
                guard sweepPx < seed.low else { return nil }
                let sweepT = (lastProbeLowPrice != nil && lastProbeLowPrice! < bar.low) ? (lastProbeLowTime ?? bar.time) : bar.time
                return PlaybookV7InitialSweep(
                    isLong: true,
                    sweepTime: sweepT,
                    sweepPrice: sweepPx,
                    swept1618: sweepPx < seed.lower1618
                )
            } else {
                let sweepPx = max(bar.high, lastProbeHighPrice ?? bar.high)
                guard sweepPx > seed.high else { return nil }
                let sweepT = (lastProbeHighPrice != nil && lastProbeHighPrice! > bar.high) ? (lastProbeHighTime ?? bar.time) : bar.time
                return PlaybookV7InitialSweep(
                    isLong: false,
                    sweepTime: sweepT,
                    sweepPrice: sweepPx,
                    swept1618: sweepPx > seed.upper1618
                )
            }
        }

        private func buildConfirmedRange(
            confirmIdx: Int,
            now: Double,
            atr: Double,
            fastConfirmed: Bool,
            retestTime: Double,
            touchedLow: Bool,
            initialSweep: PlaybookV7InitialSweep?,
            settings: PlaybookV7Settings
        ) -> PlaybookV7Range {
            let formationBars = max(1, confirmIdx - min(seed.highIndex, seed.lowIndex) + 1)
            let span = seed.high - seed.low
            let spanPct = span / max(seed.low, 1e-9) * 100.0
            let refAtr = max(atr, seed.unit, 1e-9)
            let isMain = span >= settings.minMainSpanAtr * refAtr
                && formationBars >= settings.minMainBars
                && spanPct >= settings.minMainSpanPct
            let lowRetest = touchedLow ? retestTime : (settings.confirmationMode == .bothSides ? firstRetestTime : nil)
            let highRetest = touchedLow ? (settings.confirmationMode == .bothSides ? firstRetestTime : nil) : retestTime
            return PlaybookV7Range(
                highTime: seed.highTime,
                high: seed.high,
                lowTime: seed.lowTime,
                low: seed.low,
                bodyHigh: seed.bodyHigh,
                bodyLow: seed.bodyLow,
                seedReadyTime: seed.seedReadyTime,
                readyTime: now,
                invalidatedAt: nil,
                highRetestTime: highRetest,
                lowRetestTime: lowRetest,
                fastConfirmed: fastConfirmed,
                tier: isMain ? .main : .sub,
                phase: .confirmed,
                formationBars: formationBars,
                atrUnit: refAtr,
                initialSweep: initialSweep
            )
        }
    }

    /// Computes simple 14-bar ATR array strictly causally.
    static func computeATR(_ bars: [Candle], length: Int = atrLength) -> [Double] {
        let n = bars.count
        guard n > 0 else { return [] }
        var tr = Array(repeating: 0.0, count: n)
        tr[0] = max(0, bars[0].high - bars[0].low)
        for i in 1..<n {
            let prevC = bars[i - 1].close
            tr[i] = max(bars[i].high, prevC) - min(bars[i].low, prevC)
        }
        var atr = Array(repeating: 0.0, count: n)
        var sum = 0.0
        for i in 0..<n {
            sum += tr[i]
            if i >= length {
                sum -= tr[i - length]
                atr[i] = sum / Double(length)
            } else {
                atr[i] = sum / Double(i + 1)
            }
        }
        return atr
    }

    static func compute(
        candles: [Candle],
        period: CandlePeriod,
        cutoffTime: Double,
        settings: PlaybookV7Settings = .default
    ) -> [PlaybookV7Range] {
        switch settings.rangeAlgorithm {
        case .swingBox:
            return computeSwingBox(candles: candles, period: period, cutoffTime: cutoffTime, settings: settings)
        case .impulse:
            return computeImpulse(candles: candles, period: period, cutoffTime: cutoffTime, settings: settings)
        }
    }

    /// Strictly causal horizontal swing-box range engine (period-adaptive, zero-lookahead):
    /// Detects genuine multi-swing consolidation boxes (`H1 -> L1 -> H2` or `L1 -> H1 -> L2`) without requiring
    /// an artificial 4xATR violent spike or letting isolated wicks hijack boundaries.
    static func computeSwingBox(
        candles: [Candle],
        period: CandlePeriod,
        cutoffTime: Double,
        settings: PlaybookV7Settings = .default
    ) -> [PlaybookV7Range] {
        let step = period.seconds
        let prof = swingProfile(for: period)
        let closed = candles
            .filter { $0.isValid && $0.confirmed && $0.time + step <= cutoffTime + 1.0 }
            .sorted { $0.time < $1.time }
        guard closed.count > max(prof.atrLength, 2 * prof.flank) + 2 else { return [] }

        let atrSeries = computeATR(closed, length: prof.atrLength)
        var shs: [(idx: Int, price: Double)] = []
        var sls: [(idx: Int, price: Double)] = []
        var confirmed: [PlaybookV7Range] = []
        var start = 0

        func isBroken(high: Double, low: Double, at i: Int) -> Bool {
            guard i > start else { return false }
            let bar = closed[i]
            let prev = closed[i - 1]
            let atr = max(atrSeries[i], 1e-9)
            let upTwoClose = prev.close > high && bar.close > high && (bar.close - high) >= 0.35 * atr
            let dnTwoClose = prev.close < low && bar.close < low && (low - bar.close) >= 0.35 * atr
            let upImpulse = (bar.close - high) >= 1.50 * atr && bar.close > bar.open
            let dnImpulse = (low - bar.close) >= 1.50 * atr && bar.close < bar.open
            let threeCloseBreak: Bool = {
                guard i >= start + 2 else { return false }
                let prev2 = closed[i - 2]
                return (prev2.close > high && prev.close > high && bar.close > high)
                    || (prev2.close < low && prev.close < low && bar.close < low)
            }()
            return upTwoClose || dnTwoClose || upImpulse || dnImpulse || threeCloseBreak
        }

        func computeBodyBounds(from loIdx: Int, to hiIdx: Int, high: Double, low: Double) -> (Double, Double) {
            let mid = low + (high - low) * 0.5
            let a = max(start, min(loIdx, hiIdx))
            let b = min(closed.count - 1, max(loIdx, hiIdx))
            var bHi = mid
            var bLo = mid
            if a <= b {
                for k in a...b {
                    let top = max(closed[k].open, closed[k].close)
                    let bot = min(closed[k].open, closed[k].close)
                    if top <= high { bHi = max(bHi, top) }
                    if bot >= low { bLo = min(bLo, bot) }
                }
            }
            bHi = min(high, max(bHi, mid + (high - mid) * 0.35))
            bLo = max(low, min(bLo, mid - (mid - low) * 0.35))
            return (bHi, bLo)
        }

        for i in closed.indices {
            let bar = closed[i]
            let now = bar.time + step

            if i > start && bar.time - closed[i - 1].time != step {
                shs.removeAll()
                sls.removeAll()
                if let last = confirmed.indices.last, confirmed[last].invalidatedAt == nil {
                    confirmed[last].invalidatedAt = bar.time
                    confirmed[last].phase = .broken
                }
                start = i
                continue
            }

            guard i - start >= prof.atrLength else { continue }
            let atr = max(atrSeries[i], 1e-9)

            // 1) Check invalidation on active confirmed box
            if let last = confirmed.indices.last, confirmed[last].invalidatedAt == nil,
               isBroken(high: confirmed[last].high, low: confirmed[last].low, at: i) {
                confirmed[last].invalidatedAt = now
                confirmed[last].phase = .broken
            }

            // 2) Detect strictly causal flank-bar swing highs and swing lows at p = i - flank
            let p = i - prof.flank
            guard p >= start + prof.flank else { continue }
            let turn = closed[p]
            var isSH = true
            var isSL = true
            for k in (p - prof.flank)..<p {
                if closed[k].high > turn.high { isSH = false }
                if closed[k].low < turn.low { isSL = false }
            }
            for k in (p + 1)...i {
                if closed[k].high >= turn.high { isSH = false }
                if closed[k].low <= turn.low { isSL = false }
            }
            if isSH {
                shs.append((p, turn.high))
                if shs.count > 14 { shs.removeFirst() }
            }
            if isSL {
                sls.append((p, turn.low))
                if sls.count > 14 { sls.removeFirst() }
            }

            // Only emit a new box when no active box exists and a fresh swing just confirmed
            if confirmed.last?.isActive(at: now) == true { continue }
            guard isSH || isSL else { continue }

            let prevReadyLimit = confirmed.last?.readyTime ?? -.infinity
            var candidate: PlaybookV7Range?

            // Case A: Fresh Swing High (H2) completes horizontal top against prior H1 + intermediate SL
            if isSH, shs.count >= 2 {
                let h2 = shs[shs.count - 1]
                for idx in stride(from: shs.count - 2, through: 0, by: -1) {
                    let h1 = shs[idx]
                    let spanBars = i - h1.idx + 1
                    if spanBars < prof.minFormBars || spanBars > prof.maxFormBars { continue }
                    if closed[h1.idx].time < prevReadyLimit { break }
                    let midSLs = sls.filter { $0.idx > h1.idx && $0.idx < h2.idx }
                    guard let lowest = midSLs.min(by: { $0.price < $1.price }) else { continue }

                    let hiPx = max(h1.price, h2.price)
                    let loPx = lowest.price
                    let span = hiPx - loPx
                    guard span > 0, loPx > 0 else { continue }
                    guard abs(h1.price - h2.price) <= prof.alignTolFrac * span else { continue }
                    guard span >= prof.minSpanAtr * atr, (span / loPx * 100.0) >= prof.minSpanPct else { continue }

                    // Purity check: no wild overshoot spikes & >=85% closes inside box during formation
                    var segMaxH = -Double.infinity
                    var segMinL = Double.infinity
                    var insideCloses = 0
                    for k in h1.idx...i {
                        let ck = closed[k]
                        if ck.high > segMaxH { segMaxH = ck.high }
                        if ck.low < segMinL { segMinL = ck.low }
                        if ck.close >= loPx && ck.close <= hiPx { insideCloses += 1 }
                    }
                    guard segMaxH <= hiPx + 0.15 * span, segMinL >= loPx - 0.15 * span else { continue }
                    guard Double(insideCloses) / Double(spanBars) >= 0.85 else { continue }
                    guard bar.close > loPx, bar.close < hiPx, (hiPx - bar.close) >= prof.minRejectFrac * span else { continue }

                    let (bHi, bLo) = computeBodyBounds(from: h1.idx, to: i, high: hiPx, low: loPx)
                    let initSweep: PlaybookV7InitialSweep? = (settings.preserveConfirmationSweep && h2.price > h1.price)
                        ? PlaybookV7InitialSweep(
                            isLong: false,
                            sweepTime: closed[h2.idx].time,
                            sweepPrice: h2.price,
                            swept1618: false
                        )
                        : nil
                    candidate = PlaybookV7Range(
                        highTime: closed[h1.idx].time,
                        high: hiPx,
                        lowTime: closed[lowest.idx].time,
                        low: loPx,
                        bodyHigh: bHi,
                        bodyLow: bLo,
                        seedReadyTime: closed[h1.idx].time + step,
                        readyTime: now,
                        invalidatedAt: nil,
                        highRetestTime: closed[h2.idx].time,
                        lowRetestTime: nil,
                        fastConfirmed: false,
                        tier: .main,
                        phase: .confirmed,
                        formationBars: spanBars,
                        atrUnit: atr,
                        initialSweep: initSweep
                    )
                    break
                }
            }

            // Case B: Fresh Swing Low (L2) completes horizontal bottom against prior L1 + intermediate SH
            if candidate == nil, isSL, sls.count >= 2 {
                let l2 = sls[sls.count - 1]
                for idx in stride(from: sls.count - 2, through: 0, by: -1) {
                    let l1 = sls[idx]
                    let spanBars = i - l1.idx + 1
                    if spanBars < prof.minFormBars || spanBars > prof.maxFormBars { continue }
                    if closed[l1.idx].time < prevReadyLimit { break }
                    let midSHs = shs.filter { $0.idx > l1.idx && $0.idx < l2.idx }
                    guard let highest = midSHs.max(by: { $0.price < $1.price }) else { continue }

                    let hiPx = highest.price
                    let loPx = min(l1.price, l2.price)
                    let span = hiPx - loPx
                    guard span > 0, loPx > 0 else { continue }
                    guard abs(l1.price - l2.price) <= prof.alignTolFrac * span else { continue }
                    guard span >= prof.minSpanAtr * atr, (span / loPx * 100.0) >= prof.minSpanPct else { continue }

                    var segMaxH = -Double.infinity
                    var segMinL = Double.infinity
                    var insideCloses = 0
                    for k in l1.idx...i {
                        let ck = closed[k]
                        if ck.high > segMaxH { segMaxH = ck.high }
                        if ck.low < segMinL { segMinL = ck.low }
                        if ck.close >= loPx && ck.close <= hiPx { insideCloses += 1 }
                    }
                    guard segMaxH <= hiPx + 0.15 * span, segMinL >= loPx - 0.15 * span else { continue }
                    guard Double(insideCloses) / Double(spanBars) >= 0.85 else { continue }
                    guard bar.close > loPx, bar.close < hiPx, (bar.close - loPx) >= prof.minRejectFrac * span else { continue }

                    let (bHi, bLo) = computeBodyBounds(from: l1.idx, to: i, high: hiPx, low: loPx)
                    let initSweep: PlaybookV7InitialSweep? = (settings.preserveConfirmationSweep && l2.price < l1.price)
                        ? PlaybookV7InitialSweep(
                            isLong: true,
                            sweepTime: closed[l2.idx].time,
                            sweepPrice: l2.price,
                            swept1618: false
                        )
                        : nil
                    candidate = PlaybookV7Range(
                        highTime: closed[highest.idx].time,
                        high: hiPx,
                        lowTime: closed[l1.idx].time,
                        low: loPx,
                        bodyHigh: bHi,
                        bodyLow: bLo,
                        seedReadyTime: closed[l1.idx].time + step,
                        readyTime: now,
                        invalidatedAt: nil,
                        highRetestTime: nil,
                        lowRetestTime: closed[l2.idx].time,
                        fastConfirmed: false,
                        tier: .main,
                        phase: .confirmed,
                        formationBars: spanBars,
                        atrUnit: atr,
                        initialSweep: initSweep
                    )
                    break
                }
            }

            if let box = candidate {
                confirmed.append(box)
            }
        }

        // Optional live provisional range preview when no confirmed box is currently active
        if settings.showProvisionalRange,
           let lastBar = closed.last,
           confirmed.last?.isActive(at: lastBar.time + step) != true,
           let lastSH = shs.last, let lastSL = sls.last {
            let lastIdx = closed.count - 1
            let anchorIdx = min(lastSH.idx, lastSL.idx)
            let formBars = lastIdx - anchorIdx + 1
            let prevEnd = confirmed.last?.invalidatedAt ?? confirmed.last?.readyTime ?? -.infinity
            let hiPx = lastSH.price
            let loPx = lastSL.price
            let span = hiPx - loPx
            let atr = max(atrSeries.last ?? 1e-9, 1e-9)
            if closed[anchorIdx].time >= prevEnd - step,
               span > 0, loPx > 0,
               formBars >= max(6, prof.minFormBars / 2), formBars <= prof.maxFormBars,
               span >= prof.minSpanAtr * atr, (span / loPx * 100.0) >= prof.minSpanPct,
               lastBar.close > loPx, lastBar.close < hiPx,
               !isBroken(high: hiPx, low: loPx, at: lastIdx) {
                let (bHi, bLo) = computeBodyBounds(from: anchorIdx, to: lastIdx, high: hiPx, low: loPx)
                let prov = PlaybookV7Range(
                    highTime: closed[lastSH.idx].time,
                    high: hiPx,
                    lowTime: closed[lastSL.idx].time,
                    low: loPx,
                    bodyHigh: bHi,
                    bodyLow: bLo,
                    seedReadyTime: closed[max(lastSH.idx, lastSL.idx)].time + step,
                    readyTime: closed[max(lastSH.idx, lastSL.idx)].time + step,
                    invalidatedAt: nil,
                    highRetestTime: nil,
                    lowRetestTime: nil,
                    fastConfirmed: false,
                    tier: .main,
                    phase: .provisional,
                    formationBars: formBars,
                    atrUnit: atr,
                    initialSweep: nil
                )
                confirmed.append(prov)
            }
        }

        return confirmed
    }

    static func computeImpulse(
        candles: [Candle],
        period: CandlePeriod,
        cutoffTime: Double,
        settings: PlaybookV7Settings = .default
    ) -> [PlaybookV7Range] {
        let step = period.seconds
        let closed = candles
            .filter { $0.isValid && $0.confirmed && $0.time + step <= cutoffTime + 1.0 }
            .sorted { $0.time < $1.time }
        guard closed.count > atrLength + flank else { return [] }

        let atrSeries = computeATR(closed, length: atrLength)
        var rising: Leg?
        var falling: Leg?
        var pending: [PendingCandidate] = []
        var confirmed: [PlaybookV7Range] = []
        var start = 0

        func isBroken(high: Double, low: Double, at i: Int) -> Bool {
            let bar = closed[i]
            let prev = closed[i - 1]
            let atr = max(atrSeries[i], 1e-9)
            let upTwoClose = prev.close > high && bar.close > high && (bar.close - high) >= 0.35 * atr
            let dnTwoClose = prev.close < low && bar.close < low && (low - bar.close) >= 0.35 * atr
            let upImpulse = (bar.close - high) >= 1.50 * atr && bar.close > bar.open
            let dnImpulse = (low - bar.close) >= 1.50 * atr && bar.close < bar.open
            let threeCloseBreak: Bool = {
                guard i >= start + 2 else { return false }
                let prev2 = closed[i - 2]
                return (prev2.close > high && prev.close > high && bar.close > high)
                    || (prev2.close < low && prev.close < low && bar.close < low)
            }()
            return upTwoClose || dnTwoClose || upImpulse || dnImpulse || threeCloseBreak
        }

        for i in closed.indices {
            let bar = closed[i]
            let now = bar.time + step
            if i > start && bar.time - closed[i - 1].time != step {
                rising = nil
                falling = nil
                pending.removeAll()
                if let last = confirmed.indices.last, confirmed[last].invalidatedAt == nil {
                    confirmed[last].invalidatedAt = bar.time
                    confirmed[last].phase = .broken
                }
                start = i
                continue
            }

            guard i - start >= atrLength else { continue }
            let atr = max(atrSeries[i], 1e-9)

            // 1) Check invalidation on active confirmed range
            if let last = confirmed.indices.last, confirmed[last].invalidatedAt == nil,
               isBroken(high: confirmed[last].high, low: confirmed[last].low, at: i) {
                confirmed[last].invalidatedAt = now
                confirmed[last].phase = .broken
            }

            // 2) Observe pending candidates only when no confirmed range is active
            let hasActive = confirmed.last?.isActive(at: now) == true
            if !hasActive {
                pending.removeAll {
                    isBroken(high: $0.seed.high, low: $0.seed.low, at: i)
                        || (i - $0.seed.seedReadyIndex > maxSeedWaitBars)
                }
                for j in pending.indices {
                    if let box = pending[j].observe(closed, at: i, step: step, atr: atr, settings: settings) {
                        if box.tier == .main || settings.showSubRanges {
                            confirmed.append(box)
                            pending.removeAll()
                            break
                        }
                    }
                }
            }

            // 3) Advance raw seed legs and enqueue newly closed seeds when no active confirmed range
            if let leg = rising, bar.low <= leg.first.low { rising = nil }
            if let leg = falling, bar.high >= leg.first.high { falling = nil }

            var newSeeds: [RawSeed] = []
            if let seed = rising?.advance(closed, at: i, seconds: step) {
                newSeeds.append(seed)
                rising = nil
            }
            if let seed = falling?.advance(closed, at: i, seconds: step) {
                newSeeds.append(seed)
                falling = nil
            }

            let stillActive = confirmed.last?.isActive(at: now) == true
            if !stillActive {
                for seed in newSeeds where !isBroken(high: seed.high, low: seed.low, at: i) {
                    if seed.highIndex >= start, seed.lowIndex >= start {
                        pending.append(PendingCandidate(seed: seed, bars: closed, start: start, last: i))
                    }
                }
            }

            // 4) Propose fresh impulse anchor after 14-bar breakout
            var priorHigh = -Double.infinity
            var priorLow = Double.infinity
            for j in (i - atrLength)..<i {
                priorHigh = max(priorHigh, closed[j].high)
                priorLow = min(priorLow, closed[j].low)
            }
            let newLow = bar.low < priorLow
            let newHigh = bar.high > priorHigh
            guard newLow != newHigh else { continue }
            if newLow, rising == nil, priorHigh - bar.low >= 4.0 * atr {
                rising = Leg(firstIndex: i, first: bar, fromLow: true, unit: atr)
            }
            if newHigh, falling == nil, bar.high - priorLow >= 4.0 * atr {
                falling = Leg(firstIndex: i, first: bar, fromLow: false, unit: atr)
            }
        }

        // Append latest live provisional range if no confirmed box is currently active
        if settings.showProvisionalRange,
           let lastBar = closed.last,
           confirmed.last?.isActive(at: lastBar.time + step) != true,
           let latestPending = pending.last {
            let seed = latestPending.seed
            let refAtr = max(atrSeries.last ?? seed.unit, seed.unit, 1e-9)
            let formBars = max(1, (closed.count - 1) - min(seed.highIndex, seed.lowIndex) + 1)
            let span = seed.high - seed.low
            let spanPct = span / max(seed.low, 1e-9) * 100.0
            let isMain = span >= settings.minMainSpanAtr * refAtr
                && formBars >= settings.minMainBars
                && spanPct >= settings.minMainSpanPct
            if isMain || settings.showSubRanges {
                let prov = PlaybookV7Range(
                    highTime: seed.highTime,
                    high: seed.high,
                    lowTime: seed.lowTime,
                    low: seed.low,
                    bodyHigh: seed.bodyHigh,
                    bodyLow: seed.bodyLow,
                    seedReadyTime: seed.seedReadyTime,
                    readyTime: seed.seedReadyTime,
                    invalidatedAt: nil,
                    highRetestTime: latestPending.firstRetestWasLow ? nil : latestPending.firstRetestTime,
                    lowRetestTime: latestPending.firstRetestWasLow ? latestPending.firstRetestTime : nil,
                    fastConfirmed: false,
                    tier: isMain ? .main : .sub,
                    phase: .provisional,
                    formationBars: formBars,
                    atrUnit: refAtr,
                    initialSweep: nil
                )
                confirmed.append(prov)
            }
        }

        return confirmed
    }
}

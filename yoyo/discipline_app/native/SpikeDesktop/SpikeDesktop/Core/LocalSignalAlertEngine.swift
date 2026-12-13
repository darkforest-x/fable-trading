import Foundation

// MARK: - Client-Side Independent Local Signal Alert Engine (Zero Host CPU / Zero Tunnel Traffic)

struct LocalOrderV3Hit: Equatable {
    let signalKind: String   // "agg_perfect" | "agg" | "spa" | "real"
    let direction: String    // "long" | "short"
    let barOpenSec: Double
    let closePrice: Double
    let title: String
    let rrText: String?
}

struct LocalFanshenHit: Equatable {
    let side: String         // "long" | "short"
    let glyph: String        // "✓" | "×"
    let barOpenSec: Double
    let extremePrice: Double
    let closePrice: Double
    let boundPrice: Double
    let k: Double
    let d: Double
}

struct LocalCloud12HHit: Equatable {
    let side: String         // "long" | "short"
    let barOpenSec: Double
    let closePrice: Double
    let boundPrice: Double
}

struct LocalTrendline4HHit: Equatable {
    let kind: String         // "break" | "touch"
    let barOpenSec: Double
    let triggerPrice: Double
    let linePrice: Double
}

struct LocalAlertDelivery: Equatable {
    let eventKey: String
    let category: String     // "order_v3" | "fanshen" | "cloud_12h"
    let ruleId: String
    let ruleTitle: String
    let symbol: String
    let timeframe: String
    let direction: String    // "long" | "short"
    let pushTitle: String
    let pushBody: String
    let summary: String
    let price: Double
    let level: Double?
    let barCloseMs: Double
    let matchedCustomIds: [Int]
}

enum LocalSignalAlertEngine {
    /// Rules that execute 100% locally on each Mac using native Swift + public OKX market data.
    static let localSupportedRuleIds: Set<String> = [
        "playbook_v3_retest_15m",
        "playbook_msb_1h",
        "order_signal_v3",
        "fanshen_markers",
        "cloud_12h_reclaim",
        "tl4h_break_1h",
        "tl4h_touch",
        "month_1618_reclaim",
    ]

    static let localSupportedCustomKinds: Set<String> = [
        "playbook_v3",
        "order_v3",
        "fanshen",
        "cloud_12h",
        "tl4h_break",
        "tl4h_touch",
    ]

    static let maxWatchlistSymbols = 50
    static let freshWindowMs: Double = 30.0 * 60_000.0
    static let closeSettleMs: Double = 4_000.0

    static func isLocallySupported(ruleId: String) -> Bool {
        localSupportedRuleIds.contains(ruleId)
    }

    static func isLocallySupported(customKind: String) -> Bool {
        localSupportedCustomKinds.contains(customKind)
    }

    static func orderV3SignalMatches(_ kind: String, allowed: [String]) -> Bool {
        let set = Set(allowed)
        if kind == "agg_perfect" {
            return set.contains("agg_perfect") || set.contains("agg")
        }
        if kind == "agg" {
            return set.contains("agg")
        }
        return set.contains(kind)
    }

    static func dedupGroup(forOrderV3Signal kind: String) -> String {
        (kind == "agg" || kind == "agg_perfect") ? "agg" : kind
    }

    /// Build fresh local default rules for a standalone/friend Mac (all disabled initially so nothing spams).
    static func localDefaultRules() -> [AlertRuleItem] {
        AlertRuleItem.fallbackDefaults.map { item in
            var copy = item
            copy.enabled = false
            copy.activatedMs = nil
            copy.lastTriggeredMs = nil
            copy.triggerCount = 0
            if copy.id == "playbook_v3_retest_15m" || copy.id == "playbook_msb_1h" || copy.id == "fanshen_markers" || copy.id == "cloud_12h_reclaim" || copy.id == "tl4h_break_1h" || copy.id == "tl4h_touch" {
                copy.params.scope = "watchlist"
            }
            return copy
        }
    }

    /// Merge persisted local rules with current canonical fallback defaults so new rules appear automatically.
    static func mergeLocalRules(saved: [AlertRuleItem]) -> [AlertRuleItem] {
        let byId = Dictionary(uniqueKeysWithValues: saved.map { ($0.id, $0) })
        return localDefaultRules().map { def in
            guard let old = byId[def.id] else { return def }
            var merged = def
            merged.enabled = isLocallySupported(ruleId: def.id) ? old.enabled : false
            merged.params = old.params
            if merged.id == "playbook_v3_retest_15m" || merged.id == "playbook_msb_1h" || merged.id == "fanshen_markers" || merged.id == "cloud_12h_reclaim" || merged.id == "order_signal_v3" || merged.id == "tl4h_break_1h" || merged.id == "tl4h_touch" {
                merged.params.scope = "watchlist"
            }
            merged.activatedMs = old.activatedMs
            merged.updatedMs = old.updatedMs
            merged.lastTriggeredMs = old.lastTriggeredMs
            merged.triggerCount = old.triggerCount
            return merged
        }
    }

    // MARK: - Pure Causal Bar Evaluators (Unit-Testable)

    /// Extract curated V3.0 signals (`agg_perfect` / `agg` / `spa` / `real`) firing on the latest closed candle.
    static func evaluateOrderV3ClosedBar(
        symbol: String,
        candles: [Candle],
        period: CandlePeriod,
        m5Candles: [Candle],
        h1Candles: [Candle],
        settings: OrderSignalV3Settings = .default
    ) -> [LocalOrderV3Hit] {
        guard candles.count >= 60, let lastBar = candles.last else { return [] }
        let snap = OrderSignalV3Engine.compute(
            symbol: symbol,
            candles: candles,
            period: period,
            m5Candles: m5Candles,
            h1Candles: h1Candles,
            settings: settings,
            cutoffTime: nil
        )
        let lastIdx = candles.count - 1
        var hits: [LocalOrderV3Hit] = []

        for agg in snap.aggLabels where agg.barIndex == lastIdx {
            let isPerf = agg.header.contains("⭐") || agg.colorHex == 0xEAB308
            hits.append(LocalOrderV3Hit(
                signalKind: isPerf ? "agg_perfect" : "agg",
                direction: agg.isBullish ? "long" : "short",
                barOpenSec: lastBar.time,
                closePrice: lastBar.close,
                title: agg.header.replacingOccurrences(of: "  ", with: " "),
                rrText: agg.rrText == "RR: -" ? nil : agg.rrText
            ))
        }

        for m in snap.markers where m.barIndex == lastIdx {
            if m.id.hasPrefix("spa_") {
                hits.append(LocalOrderV3Hit(
                    signalKind: "spa",
                    direction: m.isBullish ? "long" : "short",
                    barOpenSec: lastBar.time,
                    closePrice: lastBar.close,
                    title: m.title,
                    rrText: nil
                ))
            } else if m.id.hasPrefix("rdt_") {
                hits.append(LocalOrderV3Hit(
                    signalKind: "real",
                    direction: m.isBullish ? "long" : "short",
                    barOpenSec: lastBar.time,
                    closePrice: lastBar.close,
                    title: m.isBullish ? "Real多" : "Real空",
                    rrText: nil
                ))
            }
        }
        return hits
    }

    /// 1:1 port of `fanshen_alerts.evaluate_closed_bar_fanshen` (Stoch(5,3,3) outside target boundary, NY weekend skipped).
    static func evaluateFanshenClosedBar(
        bars: [Candle],
        lowerBound: Double,
        upperBound: Double,
        readySec: Double,
        expiresSec: Double
    ) -> LocalFanshenHit? {
        let n = bars.count
        guard n >= 10, lowerBound.isFinite, upperBound.isFinite, lowerBound > 0, lowerBound < upperBound else {
            return nil
        }
        let last = bars[n - 1]
        guard last.time >= readySec && last.time < expiresSec else { return nil }
        guard !SpikeCloudV19Engine.isNyWeekend(epochSeconds: last.time) else { return nil }

        var rawK = Array(repeating: Double.nan, count: n)
        for i in 4..<n {
            var hi = -Double.infinity
            var lo = Double.infinity
            for j in (i - 4)...i {
                hi = max(hi, bars[j].high)
                lo = min(lo, bars[j].low)
            }
            let span = hi - lo
            rawK[i] = span > 1e-12 ? (bars[i].close - lo) / span * 100.0 : 50.0
        }
        var kArr = Array(repeating: Double.nan, count: n)
        for i in 6..<n {
            let a = rawK[i - 2], b = rawK[i - 1], c = rawK[i]
            if a.isFinite && b.isFinite && c.isFinite { kArr[i] = (a + b + c) / 3.0 }
        }
        var dArr = Array(repeating: Double.nan, count: n)
        for i in 8..<n {
            let a = kArr[i - 2], b = kArr[i - 1], c = kArr[i]
            if a.isFinite && b.isFinite && c.isFinite { dArr[i] = (a + b + c) / 3.0 }
        }

        let kPrev = kArr[n - 2], dPrev = dArr[n - 2]
        let kNow = kArr[n - 1], dNow = dArr[n - 1]
        guard kPrev.isFinite, dPrev.isFinite, kNow.isFinite, dNow.isFinite else { return nil }

        let crossUp = kNow > dNow && kPrev <= dPrev
        let crossDown = kNow < dNow && kPrev >= dPrev
        if crossUp && kNow < 20.0 && dNow < 20.0 && last.low < lowerBound {
            return LocalFanshenHit(
                side: "long", glyph: "✓", barOpenSec: last.time,
                extremePrice: last.low, closePrice: last.close, boundPrice: lowerBound,
                k: (kNow * 100).rounded() / 100, d: (dNow * 100).rounded() / 100
            )
        }
        if crossDown && kNow > 80.0 && dNow > 80.0 && last.high > upperBound {
            return LocalFanshenHit(
                side: "short", glyph: "×", barOpenSec: last.time,
                extremePrice: last.high, closePrice: last.close, boundPrice: upperBound,
                k: (kNow * 100).rounded() / 100, d: (dNow * 100).rounded() / 100
            )
        }
        return nil
    }

    /// Causal closed 12H bar check: trend-aligned EMA20/50 cloud wick outside weekly 1.618 closing back inside.
    static func evaluateCloud12HClosedBar(
        h12Bars: [Candle],
        lower1618: Double,
        upper1618: Double,
        readySec: Double,
        expiresSec: Double
    ) -> LocalCloud12HHit? {
        guard h12Bars.count >= 55, let last = h12Bars.last else { return nil }
        guard last.time >= readySec && last.time < expiresSec else { return nil }
        guard lower1618.isFinite, upper1618.isFinite, lower1618 > 0, lower1618 < upper1618 else { return nil }

        let closes = h12Bars.map(\.close)
        let ema20 = calcEMA(closes, period: 20)
        let ema50 = calcEMA(closes, period: 50)
        guard let e20 = ema20.last, let e50 = ema50.last, e20.isFinite, e50.isFinite else { return nil }

        // Bullish cloud + lower-rail pierce + close reclaimed inside
        if e20 > e50 && last.low < lower1618 && last.close > lower1618 {
            return LocalCloud12HHit(side: "long", barOpenSec: last.time, closePrice: last.close, boundPrice: lower1618)
        }
        // Bearish cloud + upper-rail pierce + close reclaimed inside
        if e20 < e50 && last.high > upper1618 && last.close < upper1618 {
            return LocalCloud12HHit(side: "short", barOpenSec: last.time, closePrice: last.close, boundPrice: upper1618)
        }
        return nil
    }

    /// Causal closed 1H bar check: pierce outside monthly first-week 1.618 and close back inside.
    static func evaluateMonth1618ReclaimClosedBar(
        h1Bars: [Candle],
        lower1618: Double,
        upper1618: Double,
        readySec: Double,
        expiresSec: Double
    ) -> LocalCloud12HHit? {
        guard let last = h1Bars.last else { return nil }
        guard last.time >= readySec && last.time < expiresSec else { return nil }
        guard lower1618.isFinite, upper1618.isFinite, lower1618 > 0, lower1618 < upper1618 else { return nil }

        if last.low < lower1618 && last.close > lower1618 {
            return LocalCloud12HHit(side: "long", barOpenSec: last.time, closePrice: last.close, boundPrice: lower1618)
        }
        if last.high > upper1618 && last.close < upper1618 {
            return LocalCloud12HHit(side: "short", barOpenSec: last.time, closePrice: last.close, boundPrice: upper1618)
        }
        return nil
    }

    /// Causal closed 1H bar check: close crosses above active 4H downward resistance trendline.
    static func evaluate4HTrendlineBreak1H(
        h1Bars: [Candle],
        h4Bars: [Candle]
    ) -> LocalTrendline4HHit? {
        guard h1Bars.count >= 2, h4Bars.count >= 35 else { return nil }
        let prev = h1Bars[h1Bars.count - 2]
        let last = h1Bars[h1Bars.count - 1]
        let lines = SpikeCloudV19Engine.compute4HTrendlines(
            chartCandles: h1Bars,
            chartPeriod: .h1,
            nativeH4Candles: h4Bars,
            cutoffTime: last.time
        )
        guard let resLine = lines.last(where: { !$0.isSupport && $0.isLive && $0.bornTime <= last.time }) else {
            return nil
        }
        let linePrev = resLine.price(at: prev.time)
        let lineNow = resLine.price(at: last.time)
        guard linePrev.isFinite, lineNow.isFinite, lineNow > 0 else { return nil }
        if prev.close <= linePrev && last.close > lineNow {
            return LocalTrendline4HHit(kind: "break", barOpenSec: last.time, triggerPrice: last.close, linePrice: lineNow)
        }
        return nil
    }

    /// Causal closed bar check (5m / 15m / 1H): high first touches/enters 0.25% zone of active 4H resistance trendline.
    static func evaluate4HTrendlineTouch(
        bars: [Candle],
        h4Bars: [Candle],
        period: CandlePeriod
    ) -> LocalTrendline4HHit? {
        guard bars.count >= 2, h4Bars.count >= 35 else { return nil }
        let prev = bars[bars.count - 2]
        let last = bars[bars.count - 1]
        let lines = SpikeCloudV19Engine.compute4HTrendlines(
            chartCandles: bars,
            chartPeriod: period,
            nativeH4Candles: h4Bars,
            cutoffTime: last.time
        )
        guard let resLine = lines.last(where: { !$0.isSupport && $0.isLive && $0.bornTime <= last.time }) else {
            return nil
        }
        let linePrev = resLine.price(at: prev.time)
        let lineNow = resLine.price(at: last.time)
        guard linePrev.isFinite, lineNow.isFinite, lineNow > 0 else { return nil }
        let touchFactor = 0.9975
        if prev.high < linePrev * touchFactor && last.high >= lineNow * touchFactor {
            return LocalTrendline4HHit(kind: "touch", barOpenSec: last.time, triggerPrice: last.high, linePrice: lineNow)
        }
        return nil
    }

    private static func calcEMA(_ values: [Double], period: Int) -> [Double] {
        guard values.count >= period, period > 0 else { return [] }
        let alpha = 2.0 / Double(period + 1)
        var out = Array(repeating: Double.nan, count: values.count)
        let seed = values.prefix(period).reduce(0.0, +) / Double(period)
        out[period - 1] = seed
        var ema = seed
        for i in period..<values.count {
            ema = alpha * values[i] + (1.0 - alpha) * ema
            out[i] = ema
        }
        return out
    }

    /// Aggregate ascending closed 5m candles into complete 15m candles (exact 3-bar groups only).
    static func aggregateComplete15m(from m5Bars: [Candle]) -> [Candle] {
        guard !m5Bars.isEmpty else { return [] }
        let bucket: Double = 900.0
        var out: [Candle] = []
        out.reserveCapacity(m5Bars.count / 3)
        var curStart: Double = -1
        var o = 0.0, h = 0.0, l = 0.0, c = 0.0, v = 0.0
        var cnt = 0
        for b in m5Bars {
            let bk = floor(b.time / bucket) * bucket
            if bk != curStart {
                if curStart >= 0 && cnt == 3 {
                    out.append(Candle(time: curStart, open: o, high: h, low: l, close: c, volume: v, confirmed: true))
                }
                curStart = bk
                o = b.open; h = b.high; l = b.low; c = b.close; v = b.volume
                cnt = 1
            } else {
                h = max(h, b.high)
                l = min(l, b.low)
                c = b.close
                v += b.volume
                cnt += 1
            }
        }
        if curStart >= 0 && cnt == 3 {
            out.append(Candle(time: curStart, open: o, high: h, low: l, close: c, volume: v, confirmed: true))
        }
        return out
    }
}

// MARK: - Background Actor Scanner (Runs Directly on Each Client Mac)

actor LocalSignalAlertScanner {
    private static let firedKeysUDKey = "spike.desktop.localFiredAlertKeys.v1"
    private static let pendingV3UDKey = "spike.desktop.playbookV3PendingRetests.v1"
    private static let weekResonanceV3UDKey = "spike.desktop.playbookV3WeekResonance.v1"

    private struct CacheKey: Hashable {
        let symbol: String
        let period: String
    }

    private var barCache: [CacheKey: [Candle]] = [:]
    private var scannedSlots: Set<String> = []
    private var firedEventKeys: [String]
    private var firedKeySet: Set<String>
    private var pendingV3Retests: [PlaybookV3PendingRetest]
    private var weekResonanceV3: [String: [String]]
    private var isScanning = false
    private var isScanningPlaybookMSB = false
    private var isScanningPlaybookV3 = false

    init() {
        let saved = UserDefaults.standard.stringArray(forKey: Self.firedKeysUDKey) ?? []
        self.firedEventKeys = saved
        self.firedKeySet = Set(saved)
        if let rawPending = UserDefaults.standard.data(forKey: Self.pendingV3UDKey),
           let decoded = try? JSONDecoder().decode([PlaybookV3PendingRetest].self, from: rawPending) {
            self.pendingV3Retests = decoded
        } else {
            self.pendingV3Retests = []
        }
        if let rawRes = UserDefaults.standard.dictionary(forKey: Self.weekResonanceV3UDKey) as? [String: [String]] {
            self.weekResonanceV3 = rawRes
        } else {
            self.weekResonanceV3 = [:]
        }
    }

    private func savePendingV3Retests() {
        if let data = try? JSONEncoder().encode(pendingV3Retests) {
            UserDefaults.standard.set(data, forKey: Self.pendingV3UDKey)
        }
    }

    private func recordWeekResonanceV3(weekKey: String, isLong: Bool, symbol: String) -> Int {
        let k = "\(weekKey)|\(isLong ? "L" : "S")"
        var syms = Set(weekResonanceV3[k] ?? [])
        syms.insert(symbol.uppercased())
        let sorted = syms.sorted()
        weekResonanceV3[k] = sorted
        if weekResonanceV3.count > 12 {
            let keepKeys = weekResonanceV3.keys.sorted().suffix(8)
            weekResonanceV3 = weekResonanceV3.filter { keepKeys.contains($0.key) }
        }
        UserDefaults.standard.set(weekResonanceV3, forKey: Self.weekResonanceV3UDKey)
        return sorted.count
    }

    private func recordFiredKey(_ key: String) -> Bool {
        if firedKeySet.contains(key) { return false }
        firedKeySet.insert(key)
        firedEventKeys.append(key)
        if firedEventKeys.count > 600 {
            let drop = firedEventKeys.count - 500
            for old in firedEventKeys.prefix(drop) { firedKeySet.remove(old) }
            firedEventKeys.removeFirst(drop)
        }
        UserDefaults.standard.set(firedEventKeys, forKey: Self.firedKeysUDKey)
        return true
    }

    /// Fetch closed candles directly from public OKX API with warm incremental memory cache.
    private func fetchClosedBars(
        symbol: String,
        period: CandlePeriod,
        targetCount: Int,
        minRequiredOpenSec: Double?,
        nowSec: Double
    ) async -> (ok: Bool, lagging: Bool, bars: [Candle]) {
        let key = CacheKey(symbol: symbol, period: period.rawValue)
        let step = period.seconds
        var byTime: [Double: Candle] = [:]
        if let existing = barCache[key] {
            for b in existing { byTime[b.time] = b }
        }

        let maxCached = byTime.keys.max() ?? 0
        let gap = maxCached > 0 ? Int((nowSec - maxCached) / step) + 4 : targetCount
        let latestLimit = byTime.count >= targetCount / 2 ? min(300, max(12, gap)) : min(300, max(targetCount, 24))

        let latest = await MonitorAPI.shared.fetchOkxDirectCandles(instId: symbol, period: period, limit: latestLimit)
        for b in latest where b.confirmed && (b.time + step) <= nowSec {
            byTime[b.time] = b
        }

        // Backfill older pages only on cold start
        if byTime.count < targetCount, let oldest = byTime.keys.min() {
            let missingBars = targetCount - byTime.count
            let neededPages = min(4, (missingBars / 280) + 1)
            let startMs = Int64((oldest - Double(missingBars + 30) * step) * 1000.0)
            let endMs = Int64((oldest - step) * 1000.0)
            if endMs > startMs {
                let older = await MonitorAPI.shared.fetchOkxHistoricalCandles(
                    instId: symbol, period: period, startMs: startMs, endMs: endMs, maxPages: neededPages
                )
                for b in older where (b.time + step) <= nowSec {
                    byTime[b.time] = b
                }
            }
        }

        var sorted = byTime.values.sorted { $0.time < $1.time }
        if sorted.count > targetCount + 60 {
            sorted = Array(sorted.suffix(targetCount + 60))
        }
        barCache[key] = sorted
        if barCache.count > 180 {
            for k in barCache.keys.prefix(barCache.count - 150) {
                barCache.removeValue(forKey: k)
            }
        }

        if let reqOpen = minRequiredOpenSec {
            guard let lastT = sorted.last?.time else { return (false, true, []) }
            if lastT < reqOpen - 1.0 {
                return (false, true, sorted)
            }
            let exact = sorted.filter { $0.time <= reqOpen + 1.0 }
            guard let exactLast = exact.last, abs(exactLast.time - reqOpen) < 1.0 else {
                return (false, false, exact)
            }
            return (true, false, exact)
        }
        return (!sorted.isEmpty, false, sorted)
    }

    func scanDue(
        nowMs: Double,
        rules: [AlertRuleItem],
        customAlerts: [CustomConditionAlertItem],
        watchlist: [String],
        v3Settings: OrderSignalV3Settings,
        monthSettings: MonthFibSettings
    ) async -> [LocalAlertDelivery] {
        guard !isScanning else { return [] }
        isScanning = true
        defer { isScanning = false }

        let wlTop50 = Array(watchlist.map { $0.uppercased() }.prefix(LocalSignalAlertEngine.maxWatchlistSymbols))
        let wlSet = Set(wlTop50)
        var deliveries: [LocalAlertDelivery] = []

        // 1) Order Signal V3.0 (5m / 15m)
        deliveries.append(contentsOf: await scanOrderV3(
            nowMs: nowMs, rules: rules, customAlerts: customAlerts,
            watchlist: wlTop50, wlSet: wlSet, v3Settings: v3Settings
        ))

        // 2) 1.618 Fanshen Check/Cross ✓/× (15m / 30m / 1H / 4H / 12H / 1D)
        deliveries.append(contentsOf: await scanFanshen(
            nowMs: nowMs, rules: rules, customAlerts: customAlerts,
            watchlist: wlTop50, wlSet: wlSet, monthSettings: monthSettings
        ))

        // 3) 12H Cloud Reclaim (12H)
        deliveries.append(contentsOf: await scanCloud12H(
            nowMs: nowMs, rules: rules, customAlerts: customAlerts,
            watchlist: wlTop50, wlSet: wlSet
        ))

        // 4) Month First-Week 1.618 Reclaim (1H)
        deliveries.append(contentsOf: await scanMonth1618Reclaim(
            nowMs: nowMs, rules: rules, watchlist: wlTop50, monthSettings: monthSettings
        ))

        // 5) 4H Trendline 1H Breakout
        deliveries.append(contentsOf: await scan4HTrendlineBreak(
            nowMs: nowMs, rules: rules, customAlerts: customAlerts,
            watchlist: wlTop50, wlSet: wlSet
        ))

        // 6) 4H Trendline Touch (5m / 15m / 1H)
        deliveries.append(contentsOf: await scan4HTrendlineTouch(
            nowMs: nowMs, rules: rules, customAlerts: customAlerts,
            watchlist: wlTop50, wlSet: wlSet
        ))

        if scannedSlots.count > 400 {
            scannedSlots = Set(scannedSlots.suffix(200))
        }
        return deliveries
    }

    // MARK: - 1. Order Signal V3.0 Scanner

    private func scanOrderV3(
        nowMs: Double,
        rules: [AlertRuleItem],
        customAlerts: [CustomConditionAlertItem],
        watchlist: [String],
        wlSet: Set<String>,
        v3Settings: OrderSignalV3Settings
    ) async -> [LocalAlertDelivery] {
        let gRule = rules.first { $0.id == "order_signal_v3" && $0.enabled }
        let cRules = customAlerts.filter { $0.enabled && $0.kind == "order_v3" }
        guard gRule != nil || !cRules.isEmpty else { return [] }

        let validTfs: [CandlePeriod] = [.m5, .m15]
        struct TfSlot {
            let period: CandlePeriod
            let targetOpenSec: Double
            let targetCloseMs: Double
            let sig: String
            let globalRule: AlertRuleItem?
            let customs: [CustomConditionAlertItem]
        }

        var dueSlots: [TfSlot] = []
        for p in validTfs {
            let tf = p.rawValue
            let gMatch = (gRule?.params.timeframes ?? []).contains(tf) ? gRule : nil
            let cMatch = cRules.filter { $0.timeframes.contains(tf) }
            guard gMatch != nil || !cMatch.isEmpty else { continue }

            let stepMs = p.seconds * 1000.0
            let curOpenMs = floor(nowMs / stepMs) * stepMs
            let targetOpenMs = curOpenMs - stepMs
            let targetCloseMs = curOpenMs
            guard nowMs >= targetCloseMs + LocalSignalAlertEngine.closeSettleMs,
                  nowMs <= targetCloseMs + LocalSignalAlertEngine.freshWindowMs else { continue }

            let anyEligibleTime = (gMatch != nil && targetCloseMs > (gMatch?.activatedMs ?? 0))
                || cMatch.contains { targetCloseMs > $0.activatedMs }
            guard anyEligibleTime else { continue }

            var sigParts: [String] = []
            if let g = gMatch {
                sigParts.append("G:\(g.params.direction ?? "both"):\((g.params.signals ?? []).sorted().joined(separator: ","))")
            }
            for c in cMatch {
                sigParts.append("C:\(c.id):\(Int64(c.activatedMs)):\((c.signals ?? []).sorted().joined(separator: ","))")
            }
            let slotKey = "v3:\(tf):\(Int64(targetOpenMs)):\(sigParts.sorted().joined(separator: "|"))"
            if scannedSlots.contains(slotKey) { continue }

            dueSlots.append(TfSlot(
                period: p, targetOpenSec: targetOpenMs / 1000.0, targetCloseMs: targetCloseMs,
                sig: slotKey, globalRule: gMatch, customs: cMatch
            ))
        }
        guard !dueSlots.isEmpty else { return [] }

        var symbolJobs: [String: [TfSlot]] = [:]
        for slot in dueSlots {
            var syms = Set<String>()
            if slot.globalRule != nil { syms.formUnion(watchlist) }
            for c in slot.customs {
                if c.targetScope == "symbol", !c.symbol.isEmpty { syms.insert(c.symbol.uppercased()) }
                else if c.targetScope == "watchlist" { syms.formUnion(watchlist) }
            }
            for s in syms { symbolJobs[s, default: []].append(slot) }
        }

        let nowSec = nowMs / 1000.0
        var laggingSlotKeys = Set<String>()
        var out: [LocalAlertDelivery] = []

        for (sym, slots) in symbolJobs.sorted(by: { $0.key < $1.key }) {
            let needM5Open = slots.map { ($0.targetCloseMs / 1000.0) - 300.0 }.max() ?? 0
            let m5Res = await fetchClosedBars(symbol: sym, period: .m5, targetCount: 1200, minRequiredOpenSec: needM5Open, nowSec: nowSec)
            if m5Res.lagging {
                for sl in slots { laggingSlotKeys.insert(sl.sig) }
                continue
            }
            guard m5Res.ok, m5Res.bars.count >= 120 else { continue }

            let h1Res = await fetchClosedBars(symbol: sym, period: .h1, targetCount: 240, minRequiredOpenSec: nil, nowSec: nowSec)

            for sl in slots {
                let m5Cutoff = (sl.targetCloseMs / 1000.0) - 300.0
                let m5Slice = m5Res.bars.filter { $0.time <= m5Cutoff + 1.0 }
                guard let last5 = m5Slice.last, abs(last5.time - m5Cutoff) < 1.0 else { continue }

                let evalBars: [Candle]
                if sl.period == .m5 {
                    evalBars = m5Slice
                } else {
                    let agg15 = LocalSignalAlertEngine.aggregateComplete15m(from: m5Slice)
                    guard let last15 = agg15.last, abs(last15.time - sl.targetOpenSec) < 1.0 else { continue }
                    evalBars = agg15
                }
                let h1Slice = h1Res.bars.filter { ($0.time + 3600.0) <= (sl.targetCloseMs / 1000.0) + 1.0 }

                let hits = LocalSignalAlertEngine.evaluateOrderV3ClosedBar(
                    symbol: sym, candles: evalBars, period: sl.period,
                    m5Candles: m5Slice, h1Candles: h1Slice, settings: v3Settings
                )
                for h in hits {
                    var gOk = false
                    if let g = sl.globalRule,
                       sl.targetCloseMs > (g.activatedMs ?? 0),
                       wlSet.contains(sym),
                       (g.params.direction ?? "both") == "both" || g.params.direction == h.direction,
                       LocalSignalAlertEngine.orderV3SignalMatches(h.signalKind, allowed: g.params.signals ?? []) {
                        gOk = true
                    }
                    let cHits = sl.customs.filter { c in
                        guard sl.targetCloseMs > c.activatedMs else { return false }
                        guard c.direction == "both" || c.direction == h.direction else { return false }
                        guard LocalSignalAlertEngine.orderV3SignalMatches(h.signalKind, allowed: c.signals ?? []) else { return false }
                        if c.targetScope == "symbol" { return c.symbol.uppercased() == sym }
                        if c.targetScope == "watchlist" { return wlSet.contains(sym) }
                        return false
                    }
                    guard gOk || !cHits.isEmpty else { continue }

                    let grp = LocalSignalAlertEngine.dedupGroup(forOrderV3Signal: h.signalKind)
                    let key = "v3:\(sym):\(sl.period.rawValue):\(grp):\(Int64(h.barOpenSec * 1000)):\(h.direction)"
                    guard recordFiredKey(key) else { continue }

                    let coin = PriceFormatter.shortSymbol(sym)
                    let emoji = h.direction == "long" ? "🟢" : "🔴"
                    let dirTxt = h.direction == "long" ? "做多" : "做空"
                    let pStr = PriceFormatter.format(h.closePrice)
                    let rrPart = h.rrText.map { " · \($0)" } ?? ""
                    let notePart = cHits.first(where: { !$0.note.isEmpty }).map { "\n备注：\($0.note)" } ?? ""
                    out.append(LocalAlertDelivery(
                        eventKey: key,
                        category: "order_v3",
                        ruleId: "order_signal_v3",
                        ruleTitle: "做单 V3 · \(sl.period.rawValue)",
                        symbol: sym,
                        timeframe: sl.period.rawValue,
                        direction: h.direction,
                        pushTitle: "\(emoji) \(coin) · \(sl.period.rawValue) \(h.title)",
                        pushBody: "方向：\(dirTxt) · 收盘：\(pStr)\(rrPart) · 本机收盘确认\(notePart)",
                        summary: "\(h.title) · 收盘 \(pStr)\(rrPart)",
                        price: h.closePrice,
                        level: nil,
                        barCloseMs: sl.targetCloseMs,
                        matchedCustomIds: cHits.map(\.id)
                    ))
                }
            }
            try? await Task.sleep(for: .milliseconds(50))
        }

        for sl in dueSlots where !laggingSlotKeys.contains(sl.sig) {
            scannedSlots.insert(sl.sig)
        }
        return out
    }

    // MARK: - 2. 1.618 Fanshen Check/Cross Scanner

    private func scanFanshen(
        nowMs: Double,
        rules: [AlertRuleItem],
        customAlerts: [CustomConditionAlertItem],
        watchlist: [String],
        wlSet: Set<String>,
        monthSettings: MonthFibSettings
    ) async -> [LocalAlertDelivery] {
        let gRule = rules.first { $0.id == "fanshen_markers" && $0.enabled }
        let cRules = customAlerts.filter { $0.enabled && $0.kind == "fanshen" }
        guard gRule != nil || !cRules.isEmpty else { return [] }

        let supportedPeriods: [CandlePeriod] = [.m15, .m30, .h1, .h4, .h12, .d1]
        struct FSlot {
            let period: CandlePeriod
            let boundary: String
            let targetOpenSec: Double
            let targetCloseMs: Double
            let sig: String
            let globalRule: AlertRuleItem?
            let customs: [CustomConditionAlertItem]
        }

        var dueSlots: [FSlot] = []
        let boundaries = ["week_1618", "month_1618", "monday_hl"]
        for p in supportedPeriods {
            let tf = p.rawValue
            let stepMs = p.seconds * 1000.0
            let curOpenMs = floor(nowMs / stepMs) * stepMs
            let targetOpenMs = curOpenMs - stepMs
            let targetCloseMs = curOpenMs
            guard nowMs >= targetCloseMs + LocalSignalAlertEngine.closeSettleMs,
                  nowMs <= targetCloseMs + LocalSignalAlertEngine.freshWindowMs else { continue }
            guard !SpikeCloudV19Engine.isNyWeekend(epochSeconds: targetOpenMs / 1000.0) else { continue }

            for bMode in boundaries {
                let gMatch: AlertRuleItem? = {
                    guard let g = gRule,
                          (g.params.timeframes ?? []).contains(tf),
                          (g.params.boundary ?? "week_1618") == bMode else { return nil }
                    return g
                }()
                let cMatch = cRules.filter { $0.timeframes.contains(tf) && $0.boundary == bMode }
                guard gMatch != nil || !cMatch.isEmpty else { continue }

                let anyEligible = (gMatch != nil && targetCloseMs > (gMatch?.activatedMs ?? 0))
                    || cMatch.contains { targetCloseMs > $0.activatedMs }
                guard anyEligible else { continue }

                let slotKey = "fs:\(tf):\(bMode):\(Int64(targetOpenMs)):\(gMatch != nil ? 1 : 0):\(cMatch.map { "\($0.id)" }.joined(separator: ","))"
                if scannedSlots.contains(slotKey) { continue }
                dueSlots.append(FSlot(
                    period: p, boundary: bMode, targetOpenSec: targetOpenMs / 1000.0,
                    targetCloseMs: targetCloseMs, sig: slotKey, globalRule: gMatch, customs: cMatch
                ))
            }
        }
        guard !dueSlots.isEmpty else { return [] }

        var symbolJobs: [String: [FSlot]] = [:]
        for sl in dueSlots {
            var syms = Set<String>()
            if sl.globalRule != nil { syms.formUnion(watchlist) }
            for c in sl.customs {
                if c.targetScope == "symbol", !c.symbol.isEmpty { syms.insert(c.symbol.uppercased()) }
                else if c.targetScope == "watchlist" { syms.formUnion(watchlist) }
            }
            for s in syms { symbolJobs[s, default: []].append(sl) }
        }

        let nowSec = nowMs / 1000.0
        var laggingSlotKeys = Set<String>()
        var out: [LocalAlertDelivery] = []

        for (sym, slots) in symbolJobs.sorted(by: { $0.key < $1.key }) {
            let needWeek = slots.contains { $0.boundary == "week_1618" || $0.boundary == "monday_hl" }
            let needMonth = slots.contains { $0.boundary == "month_1618" }

            var weeks: [V19WeekRange] = []
            var months: [MonthFirstWeekRange] = []
            if needWeek || needMonth {
                let h1Count = needMonth ? 520 : 220
                let h1Res = await fetchClosedBars(symbol: sym, period: .h1, targetCount: h1Count, minRequiredOpenSec: nil, nowSec: nowSec)
                if needWeek {
                    weeks = SpikeCloudV19Engine.buildWeeks(candles: h1Res.bars, period: .h1, h4Candles: [], backendWeeks: [], cutoffTime: nowSec)
                }
                if needMonth {
                    months = LevelProjection.mergedMonthRanges(candles: h1Res.bars, period: .h1, authoritative: [], settings: monthSettings, cutoffTime: nowSec)
                }
            }

            for sl in slots {
                let bounds: (lo: Double, hi: Double, ready: Double, exp: Double)? = {
                    if sl.boundary == "month_1618" {
                        guard let m = months.last(where: { (sl.targetOpenSec >= $0.readyMs / 1000.0) && (sl.targetOpenSec < $0.expiresMs / 1000.0) }) else { return nil }
                        return (m.lower, m.upper, m.readyMs / 1000.0, m.expiresMs / 1000.0)
                    } else {
                        guard let w = weeks.last(where: { sl.targetOpenSec >= $0.readyTime && sl.targetOpenSec < $0.expiresTime }) else { return nil }
                        return sl.boundary == "monday_hl"
                            ? (w.low, w.high, w.readyTime, w.expiresTime)
                            : (w.lower1618, w.upper1618, w.readyTime, w.expiresTime)
                    }
                }()
                guard let b = bounds else { continue }

                let barRes = await fetchClosedBars(symbol: sym, period: sl.period, targetCount: 20, minRequiredOpenSec: sl.targetOpenSec, nowSec: nowSec)
                if barRes.lagging {
                    laggingSlotKeys.insert(sl.sig)
                    continue
                }
                guard barRes.ok, let hit = LocalSignalAlertEngine.evaluateFanshenClosedBar(
                    bars: barRes.bars, lowerBound: b.lo, upperBound: b.hi, readySec: b.ready, expiresSec: b.exp
                ) else { continue }

                var gOk = false
                if let g = sl.globalRule,
                   sl.targetCloseMs > (g.activatedMs ?? 0),
                   wlSet.contains(sym),
                   (g.params.direction ?? "both") == "both" || g.params.direction == hit.side {
                    gOk = true
                }
                let cHits = sl.customs.filter { c in
                    guard sl.targetCloseMs > c.activatedMs else { return false }
                    guard c.direction == "both" || c.direction == hit.side else { return false }
                    if c.targetScope == "symbol" { return c.symbol.uppercased() == sym }
                    if c.targetScope == "watchlist" { return wlSet.contains(sym) }
                    return false
                }
                guard gOk || !cHits.isEmpty else { continue }

                let key = "fs:\(sym):\(sl.period.rawValue):\(sl.boundary):\(Int64(hit.barOpenSec * 1000)):\(hit.side)"
                guard recordFiredKey(key) else { continue }

                let coin = PriceFormatter.shortSymbol(sym)
                let emoji = hit.side == "long" ? "🟢" : "🔴"
                let glyphTxt = hit.side == "long" ? "✓ 绿勾做多" : "× 红叉做空"
                let bLabel = sl.boundary == "month_1618" ? "月1.618外" : (sl.boundary == "monday_hl" ? "周一高低外" : "周1.618外")
                let pStr = PriceFormatter.format(hit.closePrice)
                let notePart = cHits.first(where: { !$0.note.isEmpty }).map { "\n备注：\($0.note)" } ?? ""
                out.append(LocalAlertDelivery(
                    eventKey: key,
                    category: "fanshen",
                    ruleId: "fanshen_markers",
                    ruleTitle: "勾叉信号 · \(sl.period.rawValue)",
                    symbol: sym,
                    timeframe: sl.period.rawValue,
                    direction: hit.side,
                    pushTitle: "\(emoji) \(coin) · \(sl.period.rawValue) 勾叉信号 (\(glyphTxt))",
                    pushBody: "边界：\(bLabel) \(PriceFormatter.format(hit.boundPrice)) · 收盘 \(pStr) · K=\(String(format: "%.1f", hit.k))/D=\(String(format: "%.1f", hit.d))\(notePart)",
                    summary: "\(glyphTxt) · \(bLabel) · 收盘 \(pStr)",
                    price: hit.closePrice,
                    level: hit.boundPrice,
                    barCloseMs: sl.targetCloseMs,
                    matchedCustomIds: cHits.map(\.id)
                ))
            }
            try? await Task.sleep(for: .milliseconds(40))
        }

        for sl in dueSlots where !laggingSlotKeys.contains(sl.sig) {
            scannedSlots.insert(sl.sig)
        }
        return out
    }

    // MARK: - 3. 12H Cloud Reclaim Scanner

    private func scanCloud12H(
        nowMs: Double,
        rules: [AlertRuleItem],
        customAlerts: [CustomConditionAlertItem],
        watchlist: [String],
        wlSet: Set<String>
    ) async -> [LocalAlertDelivery] {
        let gRule = rules.first { $0.id == "cloud_12h_reclaim" && $0.enabled }
        let cRules = customAlerts.filter { $0.enabled && $0.kind == "cloud_12h" }
        guard gRule != nil || !cRules.isEmpty else { return [] }

        let stepMs = CandlePeriod.h12.seconds * 1000.0
        let curOpenMs = floor(nowMs / stepMs) * stepMs
        let targetOpenMs = curOpenMs - stepMs
        let targetCloseMs = curOpenMs
        guard nowMs >= targetCloseMs + LocalSignalAlertEngine.closeSettleMs,
              nowMs <= targetCloseMs + LocalSignalAlertEngine.freshWindowMs else { return [] }

        let anyEligible = (gRule != nil && targetCloseMs > (gRule?.activatedMs ?? 0))
            || cRules.contains { targetCloseMs > $0.activatedMs }
        guard anyEligible else { return [] }

        let slotKey = "c12:\(Int64(targetOpenMs)):\(gRule != nil ? 1 : 0):\(cRules.map { "\($0.id)" }.joined(separator: ","))"
        if scannedSlots.contains(slotKey) { return [] }

        var syms = Set<String>()
        if gRule != nil { syms.formUnion(watchlist) }
        for c in cRules {
            if c.targetScope == "symbol", !c.symbol.isEmpty { syms.insert(c.symbol.uppercased()) }
            else if c.targetScope == "watchlist" { syms.formUnion(watchlist) }
        }

        let nowSec = nowMs / 1000.0
        let targetOpenSec = targetOpenMs / 1000.0
        var lagging = false
        var out: [LocalAlertDelivery] = []

        for sym in syms.sorted() {
            let h12Res = await fetchClosedBars(symbol: sym, period: .h12, targetCount: 100, minRequiredOpenSec: targetOpenSec, nowSec: nowSec)
            if h12Res.lagging { lagging = true; continue }
            guard h12Res.ok else { continue }

            let h1Res = await fetchClosedBars(symbol: sym, period: .h1, targetCount: 200, minRequiredOpenSec: nil, nowSec: nowSec)
            let weeks = SpikeCloudV19Engine.buildWeeks(candles: h1Res.bars, period: .h1, h4Candles: [], backendWeeks: [], cutoffTime: nowSec)
            guard let w = weeks.last(where: { targetOpenSec >= $0.readyTime && targetOpenSec < $0.expiresTime }) else { continue }

            guard let hit = LocalSignalAlertEngine.evaluateCloud12HClosedBar(
                h12Bars: h12Res.bars, lower1618: w.lower1618, upper1618: w.upper1618,
                readySec: w.readyTime, expiresSec: w.expiresTime
            ) else { continue }

            var gOk = false
            if let g = gRule,
               targetCloseMs > (g.activatedMs ?? 0),
               wlSet.contains(sym),
               (g.params.direction ?? "both") == "both" || g.params.direction == hit.side {
                gOk = true
            }
            let cHits = cRules.filter { c in
                guard targetCloseMs > c.activatedMs else { return false }
                guard c.direction == "both" || c.direction == hit.side else { return false }
                if c.targetScope == "symbol" { return c.symbol.uppercased() == sym }
                if c.targetScope == "watchlist" { return wlSet.contains(sym) }
                return false
            }
            guard gOk || !cHits.isEmpty else { continue }

            let key = "c12:\(sym):\(Int64(hit.barOpenSec * 1000)):\(hit.side)"
            guard recordFiredKey(key) else { continue }

            let coin = PriceFormatter.shortSymbol(sym)
            let emoji = hit.side == "long" ? "🟢" : "🔴"
            let sideTxt = hit.side == "long" ? "多头下轨收回" : "空头上轨收回"
            let pStr = PriceFormatter.format(hit.closePrice)
            let notePart = cHits.first(where: { !$0.note.isEmpty }).map { "\n备注：\($0.note)" } ?? ""
            out.append(LocalAlertDelivery(
                eventKey: key,
                category: "cloud_12h",
                ruleId: "cloud_12h_reclaim",
                ruleTitle: "12H 云带收回",
                symbol: sym,
                timeframe: "12H",
                direction: hit.side,
                pushTitle: "\(emoji) \(coin) · 12H 云带插针收回 (\(sideTxt))",
                pushBody: "周1.618 \(PriceFormatter.format(hit.boundPrice)) · 收盘 \(pStr) · 本机收盘确认\(notePart)",
                summary: "\(sideTxt) · 收盘 \(pStr)",
                price: hit.closePrice,
                level: hit.boundPrice,
                barCloseMs: targetCloseMs,
                matchedCustomIds: cHits.map(\.id)
            ))
        }

        if !lagging {
            scannedSlots.insert(slotKey)
        }
        return out
    }

    // MARK: - 4. Month First-Week 1.618 Reclaim Scanner (1H)

    private func scanMonth1618Reclaim(
        nowMs: Double,
        rules: [AlertRuleItem],
        watchlist: [String],
        monthSettings: MonthFibSettings
    ) async -> [LocalAlertDelivery] {
        guard let gRule = rules.first(where: { $0.id == "month_1618_reclaim" && $0.enabled }) else { return [] }
        let stepMs = CandlePeriod.h1.seconds * 1000.0
        let curOpenMs = floor(nowMs / stepMs) * stepMs
        let targetOpenMs = curOpenMs - stepMs
        let targetCloseMs = curOpenMs
        guard nowMs >= targetCloseMs + LocalSignalAlertEngine.closeSettleMs,
              nowMs <= targetCloseMs + LocalSignalAlertEngine.freshWindowMs,
              targetCloseMs > (gRule.activatedMs ?? 0) else { return [] }

        let slotKey = "m1618:\(Int64(targetOpenMs))"
        if scannedSlots.contains(slotKey) { return [] }

        let nowSec = nowMs / 1000.0
        let targetOpenSec = targetOpenMs / 1000.0
        var lagging = false
        var out: [LocalAlertDelivery] = []

        for sym in watchlist {
            let h1Res = await fetchClosedBars(symbol: sym, period: .h1, targetCount: 520, minRequiredOpenSec: targetOpenSec, nowSec: nowSec)
            if h1Res.lagging { lagging = true; continue }
            guard h1Res.ok else { continue }

            let months = LevelProjection.mergedMonthRanges(candles: h1Res.bars, period: .h1, authoritative: [], settings: monthSettings, cutoffTime: nowSec)
            guard let m = months.last(where: { (targetOpenSec >= $0.readyMs / 1000.0) && (targetOpenSec < $0.expiresMs / 1000.0) }) else { continue }
            guard let hit = LocalSignalAlertEngine.evaluateMonth1618ReclaimClosedBar(
                h1Bars: h1Res.bars, lower1618: m.lower, upper1618: m.upper,
                readySec: m.readyMs / 1000.0, expiresSec: m.expiresMs / 1000.0
            ) else { continue }

            let key = "m1618:\(sym):\(Int64(hit.barOpenSec * 1000)):\(hit.side)"
            guard recordFiredKey(key) else { continue }

            let coin = PriceFormatter.shortSymbol(sym)
            let emoji = hit.side == "long" ? "🟢" : "🔴"
            let sideTxt = hit.side == "long" ? "下轨收回" : "上轨收回"
            let pStr = PriceFormatter.format(hit.closePrice)
            out.append(LocalAlertDelivery(
                eventKey: key,
                category: "month_1618",
                ruleId: "month_1618_reclaim",
                ruleTitle: "月首周 1.618 收回",
                symbol: sym,
                timeframe: "1H",
                direction: hit.side,
                pushTitle: "\(emoji) \(coin) · 月首周 1.618 收回 (\(sideTxt))",
                pushBody: "月首周 1.618 \(PriceFormatter.format(hit.boundPrice)) · 1H 收盘 \(pStr)",
                summary: "月 1.618 \(sideTxt) · 收盘 \(pStr)",
                price: hit.closePrice,
                level: hit.boundPrice,
                barCloseMs: targetCloseMs,
                matchedCustomIds: []
            ))
            try? await Task.sleep(for: .milliseconds(35))
        }
        if !lagging { scannedSlots.insert(slotKey) }
        return out
    }

    // MARK: - 5. 4H Trendline 1H Breakout Scanner

    private func scan4HTrendlineBreak(
        nowMs: Double,
        rules: [AlertRuleItem],
        customAlerts: [CustomConditionAlertItem],
        watchlist: [String],
        wlSet: Set<String>
    ) async -> [LocalAlertDelivery] {
        let gRule = rules.first { $0.id == "tl4h_break_1h" && $0.enabled }
        let cRules = customAlerts.filter { $0.enabled && $0.kind == "tl4h_break" }
        guard gRule != nil || !cRules.isEmpty else { return [] }

        let stepMs = CandlePeriod.h1.seconds * 1000.0
        let curOpenMs = floor(nowMs / stepMs) * stepMs
        let targetOpenMs = curOpenMs - stepMs
        let targetCloseMs = curOpenMs
        guard nowMs >= targetCloseMs + LocalSignalAlertEngine.closeSettleMs,
              nowMs <= targetCloseMs + LocalSignalAlertEngine.freshWindowMs else { return [] }

        let anyEligible = (gRule != nil && targetCloseMs > (gRule?.activatedMs ?? 0))
            || cRules.contains { targetCloseMs > $0.activatedMs }
        guard anyEligible else { return [] }

        let slotKey = "tl4b:\(Int64(targetOpenMs)):\(gRule != nil ? 1 : 0):\(cRules.map { "\($0.id)" }.joined(separator: ","))"
        if scannedSlots.contains(slotKey) { return [] }

        var syms = Set<String>()
        if gRule != nil { syms.formUnion(watchlist) }
        for c in cRules {
            if c.targetScope == "symbol", !c.symbol.isEmpty { syms.insert(c.symbol.uppercased()) }
            else if c.targetScope == "watchlist" { syms.formUnion(watchlist) }
        }

        let nowSec = nowMs / 1000.0
        let targetOpenSec = targetOpenMs / 1000.0
        var lagging = false
        var out: [LocalAlertDelivery] = []

        for sym in syms.sorted() {
            let h1Res = await fetchClosedBars(symbol: sym, period: .h1, targetCount: 40, minRequiredOpenSec: targetOpenSec, nowSec: nowSec)
            if h1Res.lagging { lagging = true; continue }
            guard h1Res.ok else { continue }

            let h4Res = await fetchClosedBars(symbol: sym, period: .h4, targetCount: 200, minRequiredOpenSec: nil, nowSec: nowSec)
            guard let hit = LocalSignalAlertEngine.evaluate4HTrendlineBreak1H(h1Bars: h1Res.bars, h4Bars: h4Res.bars) else { continue }

            let gOk = (gRule != nil && targetCloseMs > (gRule?.activatedMs ?? 0) && wlSet.contains(sym))
            let cHits = cRules.filter { c in
                guard targetCloseMs > c.activatedMs else { return false }
                if c.targetScope == "symbol" { return c.symbol.uppercased() == sym }
                if c.targetScope == "watchlist" { return wlSet.contains(sym) }
                return false
            }
            guard gOk || !cHits.isEmpty else { continue }

            let key = "tl4b:\(sym):\(Int64(hit.barOpenSec * 1000))"
            guard recordFiredKey(key) else { continue }

            let coin = PriceFormatter.shortSymbol(sym)
            let pStr = PriceFormatter.format(hit.triggerPrice)
            let lStr = PriceFormatter.format(hit.linePrice)
            let notePart = cHits.first(where: { !$0.note.isEmpty }).map { "\n备注：\($0.note)" } ?? ""
            out.append(LocalAlertDelivery(
                eventKey: key,
                category: "tl4h_break",
                ruleId: "tl4h_break_1h",
                ruleTitle: "4H 趋势线上破",
                symbol: sym,
                timeframe: "1H",
                direction: "long",
                pushTitle: "🟢 \(coin) · 1H 收盘上破 4H 趋势线",
                pushBody: "趋势线 \(lStr) · 1H 收盘 \(pStr)\(notePart)",
                summary: "1H 上破趋势线 \(lStr) · 收盘 \(pStr)",
                price: hit.triggerPrice,
                level: hit.linePrice,
                barCloseMs: targetCloseMs,
                matchedCustomIds: cHits.map(\.id)
            ))
            try? await Task.sleep(for: .milliseconds(35))
        }
        if !lagging { scannedSlots.insert(slotKey) }
        return out
    }

    // MARK: - 6. 4H Trendline Touch Scanner (5m / 15m / 1H)

    private func scan4HTrendlineTouch(
        nowMs: Double,
        rules: [AlertRuleItem],
        customAlerts: [CustomConditionAlertItem],
        watchlist: [String],
        wlSet: Set<String>
    ) async -> [LocalAlertDelivery] {
        let gRule = rules.first { $0.id == "tl4h_touch" && $0.enabled }
        let cRules = customAlerts.filter { $0.enabled && $0.kind == "tl4h_touch" }
        guard gRule != nil || !cRules.isEmpty else { return [] }

        let candidateTfs: [CandlePeriod] = [.m5, .m15, .h1]
        let nowSec = nowMs / 1000.0
        var out: [LocalAlertDelivery] = []

        for period in candidateTfs {
            let tfKey = period.rawValue
            let stepMs = period.seconds * 1000.0
            let curOpenMs = floor(nowMs / stepMs) * stepMs
            let targetOpenMs = curOpenMs - stepMs
            let targetCloseMs = curOpenMs
            guard nowMs >= targetCloseMs + LocalSignalAlertEngine.closeSettleMs,
                  nowMs <= targetCloseMs + LocalSignalAlertEngine.freshWindowMs else { continue }

            let gMatch = (gRule != nil && (gRule?.params.timeframes ?? ["1H"]).contains(tfKey) && targetCloseMs > (gRule?.activatedMs ?? 0))
            let cMatch = cRules.filter { ($0.timeframes.isEmpty ? ["1H"] : $0.timeframes).contains(tfKey) && targetCloseMs > $0.activatedMs }
            guard gMatch || !cMatch.isEmpty else { continue }

            let slotKey = "tl4t:\(tfKey):\(Int64(targetOpenMs)):\(gMatch ? 1 : 0):\(cMatch.map { "\($0.id)" }.joined(separator: ","))"
            if scannedSlots.contains(slotKey) { continue }

            var syms = Set<String>()
            if gMatch { syms.formUnion(watchlist) }
            for c in cMatch {
                if c.targetScope == "symbol", !c.symbol.isEmpty { syms.insert(c.symbol.uppercased()) }
                else if c.targetScope == "watchlist" { syms.formUnion(watchlist) }
            }

            let targetOpenSec = targetOpenMs / 1000.0
            var lagging = false
            for sym in syms.sorted() {
                let res = await fetchClosedBars(symbol: sym, period: period, targetCount: 30, minRequiredOpenSec: targetOpenSec, nowSec: nowSec)
                if res.lagging { lagging = true; continue }
                guard res.ok else { continue }

                let h4Res = await fetchClosedBars(symbol: sym, period: .h4, targetCount: 200, minRequiredOpenSec: nil, nowSec: nowSec)
                guard let hit = LocalSignalAlertEngine.evaluate4HTrendlineTouch(bars: res.bars, h4Bars: h4Res.bars, period: period) else { continue }

                let gOk = gMatch && wlSet.contains(sym)
                let cHits = cMatch.filter { c in
                    if c.targetScope == "symbol" { return c.symbol.uppercased() == sym }
                    if c.targetScope == "watchlist" { return wlSet.contains(sym) }
                    return false
                }
                guard gOk || !cHits.isEmpty else { continue }

                let key = "tl4t:\(sym):\(tfKey):\(Int64(hit.barOpenSec * 1000))"
                guard recordFiredKey(key) else { continue }

                let coin = PriceFormatter.shortSymbol(sym)
                let pStr = PriceFormatter.format(hit.triggerPrice)
                let lStr = PriceFormatter.format(hit.linePrice)
                let notePart = cHits.first(where: { !$0.note.isEmpty }).map { "\n备注：\($0.note)" } ?? ""
                out.append(LocalAlertDelivery(
                    eventKey: key,
                    category: "tl4h_touch",
                    ruleId: "tl4h_touch",
                    ruleTitle: "4H 趋势线触达 · \(tfKey)",
                    symbol: sym,
                    timeframe: tfKey,
                    direction: "long",
                    pushTitle: "⚡ \(coin) · \(tfKey) 触达 4H 趋势线",
                    pushBody: "趋势线 \(lStr) · 最高触及 \(pStr)\(notePart)",
                    summary: "\(tfKey) 触达趋势线 \(lStr) · 最高 \(pStr)",
                    price: hit.triggerPrice,
                    level: hit.linePrice,
                    barCloseMs: targetCloseMs,
                    matchedCustomIds: cHits.map(\.id)
                ))
                try? await Task.sleep(for: .milliseconds(35))
            }
            if !lagging { scannedSlots.insert(slotKey) }
        }
        return out
    }

    // MARK: - 7. Watchlist SPIKE Playbook M1–M4 Fresh MSB Desktop Alert Scanner (1H Closed Bar)

    /// Scans the user's watchlist once per closed 1H bar for fresh M1–M4 right-side MSB breakouts.
    /// Runs independently of `usesLocalPriceAlerts` so macOS desktop popups work seamlessly in both local & standalone modes.
    func scanPlaybookMSB(
        nowMs: Double,
        enabled: Bool,
        activatedMs: Double,
        watchlist: [String]
    ) async -> [LocalAlertDelivery] {
        guard enabled, !isScanningPlaybookMSB else { return [] }
        let stepMs = CandlePeriod.h1.seconds * 1000.0
        let curOpenMs = floor(nowMs / stepMs) * stepMs
        let targetOpenMs = curOpenMs - stepMs
        let targetCloseMs = curOpenMs
        guard nowMs >= targetCloseMs + LocalSignalAlertEngine.closeSettleMs,
              nowMs <= targetCloseMs + LocalSignalAlertEngine.freshWindowMs,
              targetCloseMs > activatedMs else { return [] }

        let slotKey = "pmsb:\(Int64(targetOpenMs))"
        if scannedSlots.contains(slotKey) { return [] }

        isScanningPlaybookMSB = true
        defer { isScanningPlaybookMSB = false }

        // Build deduplicated target list: top 30 watchlist symbols + BTC/ETH guaranteed
        var symbols: [String] = []
        var seen = Set<String>()
        for raw in watchlist.prefix(30) {
            let norm = raw.uppercased()
            if !norm.isEmpty && seen.insert(norm).inserted {
                symbols.append(norm)
            }
        }
        for core in ["BTC-USDT-SWAP", "ETH-USDT-SWAP"] {
            if seen.insert(core).inserted {
                symbols.append(core)
            }
        }
        guard !symbols.isEmpty else { return [] }

        let nowSec = nowMs / 1000.0
        let targetOpenSec = targetOpenMs / 1000.0

        // Fetch BTC 1H closed bars first for M4-A SMT divergence & M4-B leader rotation
        let btcH1Res = await fetchClosedBars(
            symbol: "BTC-USDT-SWAP",
            period: .h1,
            targetCount: 220,
            minRequiredOpenSec: targetOpenSec,
            nowSec: nowSec
        )
        if btcH1Res.lagging { return [] }
        let btcH1Bars = btcH1Res.ok ? btcH1Res.bars : []

        var lagging = false
        var out: [LocalAlertDelivery] = []

        for sym in symbols {
            let h1Bars: [Candle]
            if sym == "BTC-USDT-SWAP" {
                guard btcH1Res.ok, btcH1Bars.count >= 40 else { continue }
                h1Bars = btcH1Bars
            } else {
                let h1Res = await fetchClosedBars(
                    symbol: sym,
                    period: .h1,
                    targetCount: 220,
                    minRequiredOpenSec: targetOpenSec,
                    nowSec: nowSec
                )
                if h1Res.lagging { lagging = true; continue }
                guard h1Res.ok, h1Res.bars.count >= 40 else { continue }
                h1Bars = h1Res.bars
            }

            let h4Res = await fetchClosedBars(
                symbol: sym,
                period: .h4,
                targetCount: 220,
                minRequiredOpenSec: nil,
                nowSec: nowSec
            )
            let h4Bars = h4Res.bars

            let weeks = SpikeCloudV19Engine.buildWeeks(
                candles: h1Bars,
                period: .h1,
                h4Candles: h4Bars,
                backendWeeks: [],
                cutoffTime: nowSec
            )
            guard !weeks.isEmpty else { continue }

            let trendlines = SpikeCloudV19Engine.compute4HTrendlines(
                chartCandles: h1Bars,
                chartPeriod: .h1,
                nativeH4Candles: h4Bars,
                cutoffTime: targetOpenSec
            )

            guard let hit = PlaybookModelEngine.evaluateFreshMSBClosedBar(
                symbol: sym,
                h1ClosedBars: h1Bars,
                weeks: weeks,
                trendlines: trendlines,
                btcH1ClosedBars: btcH1Bars
            ) else {
                if sym != "BTC-USDT-SWAP" {
                    try? await Task.sleep(for: .milliseconds(35))
                }
                continue
            }

            let key = "pmsb:\(sym):\(Int64(hit.barOpenSec * 1000)):\(hit.kind.rawValue)"
            guard recordFiredKey(key) else { continue }

            let coin = PriceFormatter.shortSymbol(sym)
            let emoji = hit.isLong ? "🟢" : "🔴"
            let dirStr = hit.isLong ? "long" : "short"
            let closeStr = PriceFormatter.format(hit.closePrice)
            let msbStr = PriceFormatter.format(hit.msbLevel)
            let stopStr = PriceFormatter.format(hit.stopLevel)
            let tpStr = PriceFormatter.format(hit.targetLevel)
            out.append(LocalAlertDelivery(
                eventKey: key,
                category: "playbook_msb",
                ruleId: "playbook_msb_1h",
                ruleTitle: "SPIKE 模型破 MSB · 1H",
                symbol: sym,
                timeframe: "1H",
                direction: dirStr,
                pushTitle: "\(emoji) \(coin) · 1H 破 MSB (\(hit.kind.shortTitle))",
                pushBody: "1H 收盘 \(closeStr) · MSB \(msbStr) · 防守 \(stopStr) · 目标 \(tpStr)",
                summary: "\(hit.kind.shortTitle) · 收盘 \(closeStr) · 目标 \(tpStr)",
                price: hit.closePrice,
                level: hit.msbLevel,
                barCloseMs: targetCloseMs,
                matchedCustomIds: []
            ))
            try? await Task.sleep(for: .milliseconds(35))
        }

        if !lagging {
            scannedSlots.insert(slotKey)
            if scannedSlots.count > 400 {
                scannedSlots = Set(scannedSlots.suffix(200))
            }
        }
        return out
    }

    // MARK: - 8. SPIKE Playbook V3.0 Two-Stage Retest Scanner (1H Swing MSB Forecast + 15m >=30% Deep Rejection Trigger)

    /// Independent two-stage causal scanner backed by `exp-playbook-m1-retest-refinement-20261206-v2`:
    /// - Stage 1 (every UTC 1H close): detects fresh true 2/2 Swing Pivot MSB (M1-C / M1-D), records causal same-week resonance,
    ///   enqueues a 12h pending watch item, and emits a Forecast alert with outer Supply/Demand + 30% line + PreFVG/TL4H/Top20 badges.
    /// - Stage 2 (every UTC 15m close): evaluates ONLY active pending items on closed UTC 15m candles. Silently invalidates on
    ///   Mid-hit / stop-breach / 12h expiry; fires a high-priority Trigger alert immediately on >=30% deep retest + 15m body reclaim.
    func scanPlaybookV3TwoStage(
        nowMs: Double,
        enabled: Bool,
        activatedMs: Double,
        watchlist: [String],
        liveQuotes: [String: Double] = [:],
        ruleParams: AlertRuleParams? = nil,
        settings: PlaybookV3Settings
    ) async -> [LocalAlertDelivery] {
        guard enabled, !isScanningPlaybookV3 else { return [] }
        isScanningPlaybookV3 = true
        defer { isScanningPlaybookV3 = false }

        let nowSec = nowMs / 1000.0
        let allowedDir = ruleParams?.direction ?? "both"
        let minScoreReq = ruleParams?.minScore ?? 0
        var out: [LocalAlertDelivery] = []

        // ---- Stage 1: Hourly UTC 1H Closed Bar Swing MSB Discovery -> Enqueue into Pending Supply/Demand Watchlist ----
        let h1StepMs = CandlePeriod.h1.seconds * 1000.0
        let h1CurOpenMs = floor(nowMs / h1StepMs) * h1StepMs
        let h1TargetOpenMs = h1CurOpenMs - h1StepMs
        let h1TargetCloseMs = h1CurOpenMs
        let h1SlotKey = "pv3h1:\(Int64(h1TargetOpenMs))"

        if nowMs >= h1TargetCloseMs + LocalSignalAlertEngine.closeSettleMs,
           nowMs <= h1TargetCloseMs + LocalSignalAlertEngine.freshWindowMs,
           h1TargetCloseMs > activatedMs,
           !scannedSlots.contains(h1SlotKey) {
            var symbols: [String] = []
            var seen = Set<String>()
            for raw in watchlist.prefix(40) {
                let norm = raw.uppercased()
                if !norm.isEmpty && seen.insert(norm).inserted { symbols.append(norm) }
            }
            for maj in PlaybookModelV3Engine.top20SwapSymbols {
                if seen.insert(maj).inserted { symbols.append(maj) }
            }

            let targetOpenSec = h1TargetOpenMs / 1000.0
            var h1Lagging = false
            var stage1Hits: [PlaybookV3MSBForecastHit] = []

            for sym in symbols {
                let h1Res = await fetchClosedBars(
                    symbol: sym,
                    period: .h1,
                    targetCount: 220,
                    minRequiredOpenSec: targetOpenSec,
                    nowSec: nowSec
                )
                if h1Res.lagging { h1Lagging = true; continue }
                guard h1Res.ok, h1Res.bars.count >= 40 else { continue }

                let h4Res = await fetchClosedBars(
                    symbol: sym,
                    period: .h4,
                    targetCount: 220,
                    minRequiredOpenSec: nil,
                    nowSec: nowSec
                )
                let weeks = SpikeCloudV19Engine.buildWeeks(
                    candles: h1Res.bars,
                    period: .h1,
                    h4Candles: h4Res.bars,
                    backendWeeks: [],
                    cutoffTime: nowSec
                )
                guard !weeks.isEmpty else { continue }

                let trendlines = SpikeCloudV19Engine.compute4HTrendlines(
                    chartCandles: h1Res.bars,
                    chartPeriod: .h1,
                    nativeH4Candles: h4Res.bars,
                    cutoffTime: targetOpenSec
                )

                if let hit = PlaybookModelV3Engine.evaluateFreshMSBForecast1H(
                    symbol: sym,
                    h1ClosedBars: h1Res.bars,
                    weeks: weeks,
                    trendlines: trendlines,
                    settings: settings
                ) {
                    stage1Hits.append(hit)
                }
                try? await Task.sleep(for: .milliseconds(25))
            }

            var pendingChanged = false
            for hit in stage1Hits {
                let resonanceCount = recordWeekResonanceV3(weekKey: hit.weekKey, isLong: hit.isLong, symbol: hit.symbol)
                let pendingId = "\(hit.symbol):\(Int64(hit.confirmBarOpenSec * 1000)):\(hit.kind.rawValue)"
                if !pendingV3Retests.contains(where: { $0.id == pendingId }) {
                    pendingV3Retests.append(PlaybookV3PendingRetest(
                        id: pendingId,
                        symbol: hit.symbol,
                        weekKey: hit.weekKey,
                        kindRaw: hit.kind.rawValue,
                        isLong: hit.isLong,
                        confirmBarOpenSec: hit.confirmBarOpenSec,
                        confirmCloseSec: hit.confirmCloseSec,
                        confirmClosePrice: hit.confirmClosePrice,
                        sweepExtreme: hit.sweepExtreme,
                        stopPrice: hit.stopPrice,
                        monH: hit.monH,
                        monL: hit.monL,
                        midPrice: hit.midPrice,
                        oppTarget: hit.oppTarget,
                        msbPrice: hit.msbPrice,
                        deepRetestPrice: hit.deepRetestPrice,
                        retestExpiresSec: hit.retestExpiresSec,
                        rangeExpiresSec: hit.rangeExpiresSec,
                        hasPreSweepFVG: hit.hasPreSweepFVG,
                        has4HTrendlineConfluence: hit.has4HTrendlineConfluence,
                        isTop20Major: hit.isTop20Major,
                        factorTags: hit.factorTags,
                        sameWeekResonanceCount: resonanceCount
                    ))
                    pendingChanged = true
                }
            }
            if pendingChanged { savePendingV3Retests() }
            if !h1Lagging {
                scannedSlots.insert(h1SlotKey)
            }
        }

        // ---- Stage 2 (Scheme B): Real-Time Intrabar Supply/Demand Zone-Touch Trigger ----
        if !pendingV3Retests.isEmpty {
            var remaining: [PlaybookV3PendingRetest] = []
            var pendingChanged = false

            for item in pendingV3Retests {
                let deadline = min(item.retestExpiresSec, item.rangeExpiresSec)
                if nowSec >= deadline {
                    pendingChanged = true
                    continue
                }
                guard let curPx = liveQuotes[item.symbol], curPx.isFinite, curPx > 0 else {
                    remaining.append(item)
                    continue
                }
                let eval = PlaybookModelV3Engine.evaluatePendingZoneTouch(
                    pending: item,
                    currentPrice: curPx,
                    nowSec: nowSec
                )
                switch eval {
                case .waiting:
                    remaining.append(item)
                case .invalidated:
                    pendingChanged = true
                case .touched(let px, let isDeep):
                    pendingChanged = true
                    let dirStr = item.isLong ? "long" : "short"
                    if allowedDir != "both" && allowedDir != dirStr { continue }
                    let swept1618 = item.factorTags.contains("+1.618") || item.factorTags.contains("-1.618")
                    let delaySec = max(0, nowSec - item.confirmCloseSec)
                    let qScore = PlaybookModelV3Engine.computeQualityScore(
                        isTop20: item.isTop20Major,
                        hasPreSweepFVG: item.hasPreSweepFVG,
                        has4HTrendline: item.has4HTrendlineConfluence,
                        swept1618: swept1618,
                        isDeepReject: isDeep,
                        isEdgeReject: !isDeep,
                        retestDelaySec: delaySec,
                        sameWeekResonance: item.sameWeekResonanceCount > 0 ? item.sameWeekResonanceCount : nil
                    )
                    if qScore.score < minScoreReq { continue }

                    let key = "pv3touch:\(item.id)"
                    guard recordFiredKey(key) else { continue }
                    let coin = PriceFormatter.shortSymbol(item.symbol)
                    let sideIcon = item.isLong ? "🟢" : "🔴"
                    let zoneName = item.isLong ? "Demand" : "Supply"
                    let actionTxt = item.isLong ? "回踩 Demand" : "反抽 Supply"
                    let zoneLo = item.isLong ? item.sweepExtreme : item.monH
                    let zoneHi = item.isLong ? item.monL : item.sweepExtreme
                    let pxStr = PriceFormatter.format(px)
                    let stopStr = PriceFormatter.format(item.stopPrice)
                    let midStr = PriceFormatter.format(item.midPrice)
                    let oppStr = PriceFormatter.format(item.oppTarget)

                    out.append(LocalAlertDelivery(
                        eventKey: key,
                        category: "playbook_v3_retest",
                        ruleId: "playbook_v3_retest_15m",
                        ruleTitle: "SPIKE V3.0 · 1H",
                        symbol: item.symbol,
                        timeframe: "1H",
                        direction: dirStr,
                        pushTitle: "\(sideIcon) \(coin) [\(qScore.shortBadge)] · 1H \(item.kindRaw) \(actionTxt)",
                        pushBody: "现价 \(pxStr) 触及 \(zoneName) (\(PriceFormatter.format(zoneLo))–\(PriceFormatter.format(zoneHi))) · 止损 \(stopStr) · 看 Mid \(midStr) / TP \(oppStr)",
                        summary: "[\(qScore.shortBadge)] \(item.kindRaw) \(actionTxt) \(pxStr)",
                        price: px,
                        level: item.isLong ? item.monL : item.monH,
                        barCloseMs: nowMs,
                        matchedCustomIds: []
                    ))
                }
            }

            if pendingChanged {
                pendingV3Retests = remaining
                savePendingV3Retests()
            }
        }

        if scannedSlots.count > 400 {
            scannedSlots = Set(scannedSlots.suffix(200))
        }
        return out
    }
}

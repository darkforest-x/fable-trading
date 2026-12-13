import Foundation

// MARK: - 1. TradingView Built-in Stochastic (`随机指数(Stochastic)`)

struct StochasticSnapshot: Equatable {
    let fingerprint: String
    let times: [Double]
    let k: [Double]
    let d: [Double]

    static let empty = StochasticSnapshot(fingerprint: "", times: [], k: [], d: [])

    var isEmpty: Bool { times.isEmpty }
}

enum StochasticEngine {
    static func compute(
        candles: [Candle],
        period: CandlePeriod,
        settings: StochasticSettings = .default,
        cutoffTime: Double? = nil
    ) -> StochasticSnapshot {
        let filtered: [Candle] = {
            guard let cutoff = cutoffTime else { return candles }
            return candles.filter { $0.time < cutoff }
        }()
        guard let first = filtered.first, let last = filtered.last else { return .empty }
        let fp = "\(filtered.count)|\(period.rawValue)|\(first.time)|\(last.time)|\(last.close)|\(last.high)|\(last.low)|\(settings.fingerprint)"

        let pK = max(1, min(200, settings.periodK))
        let sK = max(1, min(100, settings.smoothK))
        let pD = max(1, min(100, settings.periodD))

        let raw = SpikeIndicatorMath.stochRaw(candles: filtered, length: pK)
        let k = SpikeIndicatorMath.sma(raw, length: sK)
        let d = SpikeIndicatorMath.sma(k, length: pD)

        return StochasticSnapshot(
            fingerprint: fp,
            times: filtered.map(\.time),
            k: k,
            d: d
        )
    }
}

// MARK: - 2. 翻身版本 V1-2025-07-06 (`owner_fanshen_v1_20250706.pine`)

struct FanshenSignalPoint: Equatable, Identifiable {
    let barIndex: Int
    let time: Double
    let isLong: Bool
    let wvfGreen: Bool
    let priceAnchor: Double // low for long, high for short (for optional main-chart ✓/×)

    var id: String { "\(barIndex)-\(isLong ? "L" : "S")" }
}

struct FanshenV1Snapshot: Equatable {
    let fingerprint: String
    let times: [Double]
    let k: [Double]
    let d: [Double]
    let wvf: [Double]
    let wvfGreen: [Bool]
    let upperBand: [Double]
    let rangeHigh: [Double]
    let rangeLow: [Double]
    let signals: [FanshenSignalPoint]

    static let empty = FanshenV1Snapshot(
        fingerprint: "",
        times: [],
        k: [],
        d: [],
        wvf: [],
        wvfGreen: [],
        upperBand: [],
        rangeHigh: [],
        rangeLow: [],
        signals: []
    )

    var isEmpty: Bool { times.isEmpty }
}

enum FanshenV1Engine {
    static func compute(
        candles: [Candle],
        period: CandlePeriod,
        settings: FanshenV1Settings = .default,
        cutoffTime: Double? = nil
    ) -> FanshenV1Snapshot {
        let filtered: [Candle] = {
            guard let cutoff = cutoffTime else { return candles }
            return candles.filter { $0.time < cutoff }
        }()
        let n = filtered.count
        guard let first = filtered.first, let last = filtered.last else { return .empty }
        let fp = "\(n)|\(period.rawValue)|\(first.time)|\(last.time)|\(last.close)|\(last.high)|\(last.low)|\(settings.fingerprint)"

        // 1. Stochastic(periodK=5, smoothK=3, periodD=3)
        let pK = max(1, min(200, settings.periodK))
        let sK = max(1, min(100, settings.smoothK))
        let pD = max(1, min(100, settings.periodD))
        let rawK = SpikeIndicatorMath.stochRaw(candles: filtered, length: pK)
        let k = SpikeIndicatorMath.sma(rawK, length: sK)
        let d = SpikeIndicatorMath.sma(k, length: pD)

        // 2. Williams Vix Fix (exact `owner_fanshen_v1_20250706.pine`)
        let pd = max(1, min(200, settings.pd))
        let bbl = max(1, min(200, settings.bbl))
        let lb = max(1, min(500, settings.lb))
        let closes = filtered.map(\.close)
        let highestClose = SpikeIndicatorMath.rollingHighest(closes, length: pd)

        var wvf = Array(repeating: Double.nan, count: n)
        for i in 0..<n {
            let hc = highestClose[i]
            if hc.isFinite && hc > 0 && filtered[i].low.isFinite {
                wvf[i] = ((hc - filtered[i].low) / hc) * 100.0
            }
        }
        let sDev = SpikeIndicatorMath.stdev(wvf, length: bbl, biased: true).map { $0.isFinite ? settings.mult * $0 : Double.nan }
        let midLine = SpikeIndicatorMath.sma(wvf, length: bbl)
        var upperBand = Array(repeating: Double.nan, count: n)
        for i in 0..<n {
            if midLine[i].isFinite && sDev[i].isFinite {
                upperBand[i] = midLine[i] + sDev[i]
            }
        }
        let wvfHigh = SpikeIndicatorMath.rollingHighest(wvf, length: lb)
        let wvfLow = SpikeIndicatorMath.rollingLowest(wvf, length: lb)
        var rangeHigh = Array(repeating: Double.nan, count: n)
        var rangeLow = Array(repeating: Double.nan, count: n)
        var wvfGreen = Array(repeating: false, count: n)

        for i in 0..<n {
            if wvfHigh[i].isFinite { rangeHigh[i] = wvfHigh[i] * settings.ph }
            if wvfLow[i].isFinite { rangeLow[i] = wvfLow[i] * settings.pl }
            let w = wvf[i]
            if w.isFinite {
                let overBand = upperBand[i].isFinite && w >= upperBand[i]
                let overRange = rangeHigh[i].isFinite && w >= rangeHigh[i]
                wvfGreen[i] = overBand || overRange
            }
        }

        // 3. Crossover / Crossunder signals in oversold (<20) / overbought (>80) zones
        var signals: [FanshenSignalPoint] = []
        for i in 1..<n {
            let k0 = k[i - 1], d0 = d[i - 1], k1 = k[i], d1 = d[i]
            guard k0.isFinite && d0.isFinite && k1.isFinite && d1.isFinite else { continue }
            let crossUp = (k0 <= d0) && (k1 > d1)
            let oversold = (k1 < 20.0) && (d1 < 20.0)
            if crossUp && oversold {
                signals.append(FanshenSignalPoint(
                    barIndex: i,
                    time: filtered[i].time,
                    isLong: true,
                    wvfGreen: wvfGreen[i],
                    priceAnchor: filtered[i].low
                ))
            }
            let crossDown = (k0 >= d0) && (k1 < d1)
            let overbought = (k1 > 80.0) && (d1 > 80.0)
            if crossDown && overbought {
                signals.append(FanshenSignalPoint(
                    barIndex: i,
                    time: filtered[i].time,
                    isLong: false,
                    wvfGreen: wvfGreen[i],
                    priceAnchor: filtered[i].high
                ))
            }
        }

        return FanshenV1Snapshot(
            fingerprint: fp,
            times: filtered.map(\.time),
            k: k,
            d: d,
            wvf: wvf,
            wvfGreen: wvfGreen,
            upperBand: upperBand,
            rangeHigh: rangeHigh,
            rangeLow: rangeLow,
            signals: signals
        )
    }
}

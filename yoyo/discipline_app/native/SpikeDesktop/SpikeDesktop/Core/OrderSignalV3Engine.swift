import Foundation
import SwiftUI

// MARK: - Snapshot Output Models

enum OrderSignalV3ShapeStyle: Equatable {
    case triangleUp
    case triangleDown
    case labelUp
    case labelDown
}

enum OrderSignalV3Size: Equatable {
    case tiny
    case small
    case normal
    case large
}

struct OrderSignalV3Marker: Equatable, Identifiable {
    let id: String
    let barIndex: Int
    let time: Double
    let isBullish: Bool
    let style: OrderSignalV3ShapeStyle
    let size: OrderSignalV3Size
    let colorHex: UInt32
    let text: String?
    let textColorHex: UInt32
    let title: String
}

struct OrderSignalV3AggLabel: Equatable, Identifiable {
    let id: String
    let barIndex: Int
    let time: Double
    let price: Double
    let isBullish: Bool
    let header: String
    let rrText: String
    let colorHex: UInt32
}

struct OrderSignalV3SRLine: Equatable, Identifiable {
    let id: String
    let startTime: Double
    let endTime: Double
    let price: Double
    let isResistance: Bool
}

struct OrderSignalV3OscBadge: Equatable {
    let time: Double
    let price: Double
    let value: Double
    let colorHex: UInt32
}

struct OrderSignalV3Snapshot: Equatable {
    let fingerprint: String
    let markers: [OrderSignalV3Marker]
    let aggLabels: [OrderSignalV3AggLabel]
    let srLines: [OrderSignalV3SRLine]
    let oscBadge: OrderSignalV3OscBadge?

    static let empty = OrderSignalV3Snapshot(
        fingerprint: "",
        markers: [],
        aggLabels: [],
        srLines: [],
        oscBadge: nil
    )
}

// MARK: - 1:1 Native Swift Port of "做单指标-正式版本【邀请使用】" (Pine v6)

enum OrderSignalV3Engine {

    // MARK: Public Entry Point

    static func compute(
        symbol: String,
        candles: [Candle],
        period: CandlePeriod,
        m5Candles: [Candle],
        h1Candles: [Candle],
        settings: OrderSignalV3Settings = .default,
        cutoffTime: Double? = nil
    ) -> OrderSignalV3Snapshot {
        let bars: [Candle] = {
            if let cut = cutoffTime {
                return candles.filter { $0.time <= cut }
            }
            return candles
        }()
        let n = bars.count
        guard n >= 20 else { return .empty }

        let m5BarsRaw: [Candle] = {
            let src = period == .m5 ? bars : m5Candles
            if let cut = cutoffTime {
                return src.filter { $0.time <= cut }
            }
            return src
        }()
        let h1BarsRaw: [Candle] = {
            let src = period == .h1 ? bars : h1Candles
            if let cut = cutoffTime {
                return src.filter { $0.time <= cut }
            }
            return src
        }()

        let m5LastT = m5BarsRaw.last?.time ?? 0
        let h1LastT = h1BarsRaw.last?.time ?? 0
        let last = bars[n - 1]
        let fp = "\(symbol)|\(period.rawValue)|\(n)|\(bars[0].time)|\(last.time)|\(last.close)|m5:\(m5BarsRaw.count):\(m5LastT)|h1:\(h1BarsRaw.count):\(h1LastT)|\(settings.fingerprint)|\(cutoffTime ?? -1)"

        // Timeframe metadata matching Pine `timeframe.period`, `timeframe.isminutes`, `timeframe.multiplier`
        let periodSec = period.seconds
        let isMinutes = periodSec < 86_400
        let tfMultiplier = max(1.0, periodSec / 60.0)
        let isNotFiveMin = (period != .m5)
        let isBTC = PriceFormatter.shortSymbol(symbol).uppercased().hasPrefix("BTC")

        let lookbackBarsUltraShort = isMinutes ? max(1, Int(Foundation.round(120.0 / tfMultiplier))) : 4
        let filterMinutes = Double(settings.ultraShortFilterHours * 60)
        let lookbackBarsUltraShort24h = isMinutes ? max(1, Int(Foundation.round(filterMinutes / tfMultiplier))) : 4
        let bars24h = min(499, max(1, isMinutes ? Int(Foundation.round(1440.0 / tfMultiplier)) : 1))
        let bars10min = isMinutes ? max(1, Int(Foundation.round(10.0 / tfMultiplier))) : 2
        let bars30mDT = max(1, Int(Foundation.round(30.0 / tfMultiplier)))

        // Base OHLCV arrays
        let open = bars.map(\.open)
        let high = bars.map(\.high)
        let low = bars.map(\.low)
        let close = bars.map(\.close)
        let volume = bars.map(\.volume)
        let timesSec = bars.map(\.time)
        let timesMs = timesSec.map { $0 * 1000.0 }
        let hl2 = (0..<n).map { (high[$0] + low[$0]) * 0.5 }
        let hlc3 = (0..<n).map { (high[$0] + low[$0] + close[$0]) / 3.0 }

        // MARK: 1. Multi-timeframe request.security alignment (5m / 10m synthesized / 15m synthesized / 60m)
        let m5Source = m5BarsRaw.isEmpty ? bars : m5BarsRaw
        let m10Source = resampleCandles(m5Source, bucketSeconds: 600)
        let m15Source = (period == .m15) ? bars : resampleCandles(m5Source, bucketSeconds: 900)
        let h1Source = h1BarsRaw.isEmpty ? resampleCandles(m5Source, bucketSeconds: 3600) : h1BarsRaw

        let m5CloseRaw = m5Source.map(\.close)
        let m5SarRaw = calcSAR(high: m5Source.map(\.high), low: m5Source.map(\.low), start: 0.005, inc: 0.001, maxVal: 0.1)
        let m5Ema13Raw = calcEMA(m5CloseRaw, length: 13)
        let m5Ema21Raw = calcEMA(m5CloseRaw, length: 21)
        let m5Ema34Raw = calcEMA(m5CloseRaw, length: 34)
        let m5Ema55Raw = calcEMA(m5CloseRaw, length: 55)

        let m10CloseRaw = m10Source.map(\.close)
        let m10SarRaw = calcSAR(high: m10Source.map(\.high), low: m10Source.map(\.low), start: 0.005, inc: 0.001, maxVal: 0.1)

        let m15CloseRaw = m15Source.map(\.close)
        let m15SarRaw = calcSAR(high: m15Source.map(\.high), low: m15Source.map(\.low), start: 0.005, inc: 0.001, maxVal: 0.1)

        let h1CloseRaw = h1Source.map(\.close)
        let h1Ema60Raw = calcEMA(h1CloseRaw, length: 60)
        let h1Ema144Raw = calcEMA(h1CloseRaw, length: 144)

        let m5Times = m5Source.map(\.time)
        let m10Times = m10Source.map(\.time)
        let m15Times = m15Source.map(\.time)
        let h1Times = h1Source.map(\.time)

        let r5Close = alignSeries(mainTimes: timesSec, mainPeriodSec: periodSec, refTimes: m5Times, refPeriodSec: 300, values: m5CloseRaw)
        let r5Sar = alignSeries(mainTimes: timesSec, mainPeriodSec: periodSec, refTimes: m5Times, refPeriodSec: 300, values: m5SarRaw)
        let r5Ema13 = alignSeries(mainTimes: timesSec, mainPeriodSec: periodSec, refTimes: m5Times, refPeriodSec: 300, values: m5Ema13Raw)
        let r5Ema21 = alignSeries(mainTimes: timesSec, mainPeriodSec: periodSec, refTimes: m5Times, refPeriodSec: 300, values: m5Ema21Raw)
        let r5Ema34 = alignSeries(mainTimes: timesSec, mainPeriodSec: periodSec, refTimes: m5Times, refPeriodSec: 300, values: m5Ema34Raw)
        let r5Ema55 = alignSeries(mainTimes: timesSec, mainPeriodSec: periodSec, refTimes: m5Times, refPeriodSec: 300, values: m5Ema55Raw)

        let r10Close = alignSeries(mainTimes: timesSec, mainPeriodSec: periodSec, refTimes: m10Times, refPeriodSec: 600, values: m10CloseRaw)
        let r10Sar = alignSeries(mainTimes: timesSec, mainPeriodSec: periodSec, refTimes: m10Times, refPeriodSec: 600, values: m10SarRaw)

        let r15Close = alignSeries(mainTimes: timesSec, mainPeriodSec: periodSec, refTimes: m15Times, refPeriodSec: 900, values: m15CloseRaw)
        let r15Sar = alignSeries(mainTimes: timesSec, mainPeriodSec: periodSec, refTimes: m15Times, refPeriodSec: 900, values: m15SarRaw)

        let r60Close = alignSeries(mainTimes: timesSec, mainPeriodSec: periodSec, refTimes: h1Times, refPeriodSec: 3600, values: h1CloseRaw)
        let r60Ema60 = alignSeries(mainTimes: timesSec, mainPeriodSec: periodSec, refTimes: h1Times, refPeriodSec: 3600, values: h1Ema60Raw)
        let spaHtfEma = alignSeries(mainTimes: timesSec, mainPeriodSec: periodSec, refTimes: h1Times, refPeriodSec: 3600, values: h1Ema144Raw)

        // Timed cache simulation matching `update_timeframe_data(...)`
        var close5mCached = [Double](repeating: .nan, count: n)
        var sar5mCached = [Double](repeating: .nan, count: n)
        var ema5m13Cached = [Double](repeating: .nan, count: n)
        var ema5m21Cached = [Double](repeating: .nan, count: n)
        var ema5m34Cached = [Double](repeating: .nan, count: n)
        var ema5m55Cached = [Double](repeating: .nan, count: n)
        var close10mCached = [Double](repeating: .nan, count: n)
        var sar10mCached = [Double](repeating: .nan, count: n)
        var close15mCached = [Double](repeating: .nan, count: n)
        var sar15mCached = [Double](repeating: .nan, count: n)
        var close60mCached = [Double](repeating: .nan, count: n)
        var ema60mCached = [Double](repeating: .nan, count: n)

        do {
            var last5: Double = 0, last10: Double = 0, last15: Double = 0, last60: Double = 0
            var c5 = Double.nan, s5 = Double.nan, e13 = Double.nan, e21 = Double.nan, e34 = Double.nan, e55 = Double.nan
            var c10 = Double.nan, s10 = Double.nan, c15 = Double.nan, s15 = Double.nan, c60 = Double.nan, e60 = Double.nan
            for i in 0..<n {
                let t = timesMs[i]
                let first = (i == 0)
                let new5 = (t - last5) >= 300_000 || first
                let new10 = (t - last10) >= 600_000 || first
                let new15 = (t - last15) >= 900_000 || first
                let new60 = (t - last60) >= 3_600_000 || first
                if new5 || !c5.isFinite { c5 = r5Close[i]; s5 = r5Sar[i]; e13 = r5Ema13[i]; e21 = r5Ema21[i]; e34 = r5Ema34[i]; e55 = r5Ema55[i]; last5 = t }
                if new10 || !c10.isFinite { c10 = r10Close[i]; s10 = r10Sar[i]; last10 = t }
                if new15 || !c15.isFinite { c15 = r15Close[i]; s15 = r15Sar[i]; last15 = t }
                if new60 || !c60.isFinite { c60 = r60Close[i]; e60 = r60Ema60[i]; last60 = t }
                close5mCached[i] = c5; sar5mCached[i] = s5
                ema5m13Cached[i] = e13; ema5m21Cached[i] = e21; ema5m34Cached[i] = e34; ema5m55Cached[i] = e55
                close10mCached[i] = c10; sar10mCached[i] = s10
                close15mCached[i] = c15; sar15mCached[i] = s15
                close60mCached[i] = c60; ema60mCached[i] = e60
            }
        }

        let cx13 = calcCross(close5mCached, ema5m13Cached)
        let cx21 = calcCross(close5mCached, ema5m21Cached)
        let cx34 = calcCross(close5mCached, ema5m34Cached)
        let cx55 = calcCross(close5mCached, ema5m55Cached)

        var longSignalFilterCommon = [Bool](repeating: false, count: n)
        var shortSignalFilterCommon = [Bool](repeating: false, count: n)
        for i in 0..<n {
            let no5mCross = !(cx13[i] || cx21[i] || cx34[i] || cx55[i])
            let bullAlign5 = ema5m13Cached[i] > ema5m21Cached[i] && ema5m21Cached[i] > ema5m34Cached[i] && ema5m34Cached[i] > ema5m55Cached[i] && no5mCross
            let bearAlign5 = ema5m13Cached[i] < ema5m21Cached[i] && ema5m21Cached[i] < ema5m34Cached[i] && ema5m34Cached[i] < ema5m55Cached[i] && no5mCross
            if isNotFiveMin {
                if isBTC {
                    longSignalFilterCommon[i] = (close10mCached[i] > sar10mCached[i] && close5mCached[i] > sar5mCached[i]) && bullAlign5
                    shortSignalFilterCommon[i] = (close10mCached[i] < sar10mCached[i] && close5mCached[i] < sar5mCached[i]) && bearAlign5
                } else {
                    longSignalFilterCommon[i] = (close10mCached[i] > sar10mCached[i] && close5mCached[i] > sar5mCached[i] && close15mCached[i] > sar15mCached[i]) && bullAlign5
                    shortSignalFilterCommon[i] = (close10mCached[i] < sar10mCached[i] && close5mCached[i] < sar5mCached[i] && close15mCached[i] < sar15mCached[i]) && bearAlign5
                }
            } else {
                longSignalFilterCommon[i] = (close10mCached[i] > sar10mCached[i] || close5mCached[i] > sar5mCached[i]) && bullAlign5
                shortSignalFilterCommon[i] = (close10mCached[i] < sar10mCached[i] || close5mCached[i] < sar5mCached[i]) && bearAlign5
            }
        }

        // MARK: 2. Global Core Series (SAR, Daily VWAP, MA13/21/34/55, ADX, MACD, RSI, Osc, STC)
        let parabolicSAR = calcSAR(high: high, low: low, start: 0.005, inc: 0.001, maxVal: 0.1)
        let vwapNew = calcDailyVWAP(hlc3: hlc3, volume: volume, timesSec: timesSec)
        let smoothVWAP = calcSMA(vwapNew, length: 5)

        let ma13 = calcEMA(close, length: 13)
        let ma21 = calcEMA(close, length: 21)
        let ma34 = calcEMA(close, length: 34)
        let ma55 = calcEMA(close, length: 55)
        var bullFilter = [Bool](repeating: false, count: n)
        var bearFilter = [Bool](repeating: false, count: n)
        for i in 0..<n {
            bullFilter[i] = ma13[i] > ma21[i] && ma21[i] > ma34[i] && ma34[i] > ma55[i]
            bearFilter[i] = ma13[i] < ma21[i] && ma21[i] < ma34[i] && ma34[i] < ma55[i]
        }

        // signalAlignmentFilter(ma13, ma55, bullFilter, bearFilter)
        let crossOver13_55 = calcCrossover(ma13, ma55)
        let crossUnder13_55 = calcCrossunder(ma13, ma55)
        var bigBull = [Bool](repeating: false, count: n)
        var bigBear = [Bool](repeating: false, count: n)
        do {
            var bA = false, sA = false
            for i in 0..<n {
                if crossOver13_55[i] { bA = true }
                if bearFilter[i] || crossUnder13_55[i] { bA = false }
                if crossUnder13_55[i] { sA = true }
                if bullFilter[i] || crossOver13_55[i] { sA = false }
                bigBull[i] = bA
                bigBear[i] = sA
            }
        }

        let (diPlusMGlobal, diMinusMGlobal, adxMGlobal) = calcADXMasanakamura(high: high, low: low, close: close, length: 14)
        let (macdGlobal, signalGlobal, _) = calcMACD(close, fast: 12, slow: 26, signal: 9)
        let rsiGlobal = calcRSI(close, length: 14)
        let trGlobal = calcTR(high: high, low: low, close: close)
        let atr14Global = calcRMA(trGlobal, length: 14)

        // Osc momentum badge
        let maOsc = calcSMA(close, length: 50)
        let diffOsc = (0..<n).map { close[$0] - maOsc[$0] }
        let absDiffOsc = diffOsc.map { $0.isFinite ? abs($0) : Double.nan }
        let maxValOsc = calcHighest(absDiffOsc, length: 50)
        var oscBadge: OrderSignalV3OscBadge? = nil
        if settings.showOscBadge, n > 0 {
            let i = n - 1
            if diffOsc[i].isFinite && maxValOsc[i].isFinite && maxValOsc[i] != 0 {
                let oscVal = diffOsc[i] / maxValOsc[i] * 100.0
                let clamped = min(100.0, max(-100.0, oscVal))
                let t = (clamped + 100.0) / 200.0
                // gradient from rgb(219,20,20) to rgb(26,144,223)
                let r = UInt32(Foundation.round(219.0 + (26.0 - 219.0) * t))
                let g = UInt32(Foundation.round(20.0 + (144.0 - 20.0) * t))
                let b = UInt32(Foundation.round(20.0 + (223.0 - 20.0) * t))
                let hex = (r << 16) | (g << 8) | b
                oscBadge = OrderSignalV3OscBadge(time: timesSec[i], price: close[i], value: oscVal, colorHex: hex)
            }
        }

        // STC Filter (Length=80, Fast=27, Slow=50)
        let (filteredLongSignal, filteredShortSignal) = calcSTCFilter(close: close, length: 80, fastLen: 27, slowLen: 50)

        // MARK: 3. Box-v6 Core (DMI 14, SSL 55, Squeeze Box 24/3/50, QQE 14/5/8/4.3)
        let (adxPlusBox, adxMinusBox, adxBox) = calcDMI(high: high, low: low, close: close, diLen: 14, adxSmooth: 14)
        let sslBox = calcSSL(high: high, low: low, close: close, length: 55)
        let boxMa = calcCOVWMA(hlc3, length: 24)
        let boxStdev = calcStdev(hlc3, length: 24).map { $0 * 3.0 }
        let boxBu = (0..<n).map { boxMa[$0] + boxStdev[$0] }
        let boxBd = (0..<n).map { boxMa[$0] - boxStdev[$0] }
        let boxBw = (0..<n).map { boxBu[$0] - boxBd[$0] }
        let boxBuh = calcHighest(boxBu, length: 24)
        let boxBdl = calcLowest(boxBd, length: 24)
        let boxHh = calcHighest(hlc3, length: 24)
        let boxLl = calcLowest(hlc3, length: 24)
        var boxSqz = [Bool](repeating: false, count: n)
        var boxBoxh = [Double](repeating: .nan, count: n)
        var boxBoxl = [Double](repeating: .nan, count: n)
        for i in 0..<n {
            let rng = boxBuh[i] - boxBdl[i]
            let sqp = (rng.isFinite && rng != 0) ? (100.0 * boxBw[i] / rng) : Double.nan
            let sq = sqp.isFinite && sqp < 50.0
            boxSqz[i] = sq
            boxBoxh[i] = sq ? boxHh[i] : hlc3[i]
            boxBoxl[i] = sq ? boxLl[i] : hlc3[i]
        }
        let boxBh = calcValueWhen(cond: boxSqz, src: boxBoxh, occurrence: 1)
        let boxBl = calcValueWhen(cond: boxSqz, src: boxBoxl, occurrence: 1)

        let (qqeUpBox, qqeDnBox) = calcQQE(high: high, low: low, len: 14, mtf: 5, smooth: 8, mult: 4.3)
        let qqeRsiBox = calcRSI(close, length: 5)
        let bsQqeUp = calcBarsSince(qqeUpBox)
        let bsQqeDn = calcBarsSince(qqeDnBox)
        let bsRsiUp = calcBarsSince(qqeRsiBox.map { $0.isFinite && $0 > 75.0 })
        let bsRsiDn = calcBarsSince(qqeRsiBox.map { $0.isFinite && $0 < 22.0 })
        var qqeWasForceUp = [Bool](repeating: false, count: n)
        var qqeWasForceDn = [Bool](repeating: false, count: n)
        for i in 1..<n {
            qqeWasForceUp[i] = qqeDnBox[i] && bsQqeUp[i - 1] >= 0 && bsRsiUp[i - 1] >= 0 && bsQqeUp[i - 1] >= bsRsiUp[i - 1]
            qqeWasForceDn[i] = qqeUpBox[i] && bsQqeDn[i - 1] >= 0 && bsRsiDn[i - 1] >= 0 && bsQqeDn[i - 1] >= bsRsiDn[i - 1]
        }
        let crossUpBoxBl = calcCrossover(close, boxBl)
        let crossDnBoxBh = calcCrossunder(close, boxBh)

        let dow = timesSec.map { pineDayOfWeek(epochSeconds: $0) }
        var bullBox = [Bool](repeating: false, count: n)
        var bearBox = [Bool](repeating: false, count: n)
        for i in 0..<n {
            let wkOk = (dow[i] != 7 && dow[i] != 1) || (adxBox[i].isFinite && adxBox[i] > 50.0)
            bullBox[i] = (close[i] > sslBox[i] && qqeUpBox[i] && !qqeWasForceDn[i] && wkOk) || (close[i] > sslBox[i] && crossUpBoxBl[i])
            bearBox[i] = (close[i] < sslBox[i] && qqeDnBox[i] && !qqeWasForceUp[i] && wkOk) || (close[i] < sslBox[i] && crossDnBoxBh[i])
        }
        // window_box_v6: 2020-01-01 to 2030-12-31
        let longEntryBox = (0..<n).map { timesSec[$0] >= 1_577_836_800 && timesSec[$0] <= 1_924_905_600 && bullBox[$0] }
        let shortEntryBox = (0..<n).map { timesSec[$0] >= 1_577_836_800 && timesSec[$0] <= 1_924_905_600 && bearBox[$0] }

        // MARK: 4. SMA-based MACD Strategy Logic
        let fastMAMacd = calcSMA(close, length: 12)
        let slowMAMacd = calcSMA(close, length: 26)
        let verySlowMAMacd = calcSMA(close, length: 200)
        let macdMacd = (0..<n).map { fastMAMacd[$0] - slowMAMacd[$0] }
        let signalMacd = calcSMA(macdMacd, length: 9)
        let histMacd = (0..<n).map { macdMacd[$0] - signalMacd[$0] }
        let slowMAMacdChg = calcChange(slowMAMacd, length: 1)
        let vslowMAMacdChg = calcChange(verySlowMAMacd, length: 1)
        let histMacdCrossUp = calcCrossover(histMacd, [Double](repeating: 0, count: n))
        let histMacdCrossDn = calcCrossunder(histMacd, [Double](repeating: 0, count: n))

        var isBlueBarMacd = [Double](repeating: 0, count: n)
        var isGreenBgMacd = [Bool](repeating: false, count: n)
        var isRedBgMacd = [Bool](repeating: false, count: n)
        for i in 0..<n {
            let isG = close[i] > fastMAMacd[i] && close[i] > slowMAMacd[i] && close[i] > verySlowMAMacd[i] && slowMAMacdChg[i] > 0
            let isR = close[i] < fastMAMacd[i] && close[i] < slowMAMacd[i] && close[i] < verySlowMAMacd[i] && slowMAMacdChg[i] < 0
            if !isG && !isR { isBlueBarMacd[i] = 1.0 }
            let closeLag26 = i >= 26 ? close[i - 26] : Double.nan
            isGreenBgMacd[i] = slowMAMacd[i] > verySlowMAMacd[i] && histMacdCrossUp[i] && macdMacd[i] > 0 && fastMAMacd[i] > slowMAMacd[i] && closeLag26 > verySlowMAMacd[i]
            isRedBgMacd[i] = slowMAMacd[i] < verySlowMAMacd[i] && histMacdCrossDn[i] && macdMacd[i] < 0 && fastMAMacd[i] < slowMAMacd[i] && closeLag26 < verySlowMAMacd[i]
        }
        let bsGreenMA = calcBarsSince(vslowMAMacdChg.map { $0.isFinite && $0 > 0 })
        let bsRedMA = calcBarsSince(vslowMAMacdChg.map { $0.isFinite && $0 < 0 })
        let hasGreenMAInLast2h = bsGreenMA.map { $0 >= 0 && $0 <= lookbackBarsUltraShort }
        let hasRedMAInLast2h = bsRedMA.map { $0 >= 0 && $0 <= lookbackBarsUltraShort }

        var longCondMacd = [Bool](repeating: false, count: n)
        var shortCondMacd = [Bool](repeating: false, count: n)
        var buySignalMacd = [Bool](repeating: false, count: n)
        var sellSignalMacd = [Bool](repeating: false, count: n)
        for i in 0..<n {
            longCondMacd[i] = fastMAMacd[i] > slowMAMacd[i] && vslowMAMacdChg[i] > 0 && close[i] > slowMAMacd[i] && isGreenBgMacd[i]
            shortCondMacd[i] = fastMAMacd[i] < slowMAMacd[i] && vslowMAMacdChg[i] < 0 && close[i] < slowMAMacd[i] && isRedBgMacd[i]
            let prevL = i > 0 ? longCondMacd[i - 1] : false
            let prevS = i > 0 ? shortCondMacd[i - 1] : false
            buySignalMacd[i] = longCondMacd[i] && !prevL && !hasRedMAInLast2h[i]
            sellSignalMacd[i] = shortCondMacd[i] && !prevS && !hasGreenMAInLast2h[i]
        }

        // MARK: 5. All 13 Sub-Signals
        let s1 = calcQuatroSMA(close: close, volume: volume)
        let s2 = calcWizard(open: open, high: high, low: low, close: close, volume: volume, hlc3: hlc3, timesMs: timesMs)
        let s3 = calcPyramid(close: close, volume: volume, diPlusM: diPlusMGlobal, diMinusM: diMinusMGlobal, adxM: adxMGlobal)
        let s4 = calcRangeFilterSignal(close: close, per: 100, mult: 3.0)
        let s5 = calcMonster(close: close, rsiGlobal: rsiGlobal)
        let s6 = calcUTBot(high: high, low: low, close: close, volume: volume, rsiGlobal: rsiGlobal, ema60m: ema60mCached)
        let s7 = calcGuaShu(close: close, sslBox: sslBox, qqeUp: qqeUpBox, qqeDn: qqeDnBox, forceUp: qqeWasForceUp, forceDn: qqeWasForceDn, adxBox: adxBox, dow: dow, crossUpBl: crossUpBoxBl, crossDnBh: crossDnBoxBh)
        let s8 = calcCrude(open: open, high: high, low: low, close: close)
        let s9 = calcEthModify(open: open, high: high, low: low, close: close, volume: volume, hlc3: hlc3, hl2: hl2)
        let s10 = calcUAlgo(open: open, high: high, low: low, close: close, hl2: hl2)
        let s11 = calcSmartMoney(high: high, low: low)
        let s12 = calcXO(close: close)
        let s13 = calcThreePeriodRSI(close: close)

        // MARK: 6. 13-Signal Grouping, Filtering & Highlight Logic
        var combinedLong = [Bool](repeating: false, count: n)
        var combinedShort = [Bool](repeating: false, count: n)
        var longTwoConsecutiveFiltered = [Bool](repeating: false, count: n)
        var shortTwoConsecutiveFiltered = [Bool](repeating: false, count: n)

        do {
            var prevL = false, prevS = false
            for i in 0..<n {
                let accL = s3.long[i] || s7.long[i] || s9.long[i]
                let accS = s3.short[i] || s7.short[i] || s9.short[i]
                let comL = s12.long[i] || s11.long[i] || s5.long[i] || s10.long[i] || s1.long[i] || s2.long[i] || s6.long[i] || s8.long[i] || s4.long[i] || s13.long[i]
                let comS = s12.short[i] || s11.short[i] || s5.short[i] || s10.short[i] || s1.short[i] || s2.short[i] || s6.short[i] || s8.short[i] || s4.short[i] || s13.short[i]
                let cL = accL || comL
                let cS = accS || comS
                combinedLong[i] = cL
                combinedShort[i] = cS

                var lHist = 0, sHist = 0
                for k in 0..<5 where i - k >= 0 {
                    if combinedLong[i - k] { lHist += 1 }
                    if combinedShort[i - k] { sHist += 1 }
                }

                let lCnt = (s3.long[i] ? 1 : 0) + (s7.long[i] ? 1 : 0) + (s5.long[i] ? 1 : 0) + (s10.long[i] ? 1 : 0) + (s9.long[i] ? 1 : 0) + (s1.long[i] ? 1 : 0) + (s2.long[i] ? 1 : 0) + (s6.long[i] ? 1 : 0) + (s8.long[i] ? 1 : 0) + (s4.long[i] ? 1 : 0) + (s11.long[i] ? 1 : 0) + (s12.long[i] ? 1 : 0) + (s13.long[i] ? 1 : 0)
                let sCnt = (s3.short[i] ? 1 : 0) + (s7.short[i] ? 1 : 0) + (s5.short[i] ? 1 : 0) + (s10.short[i] ? 1 : 0) + (s9.short[i] ? 1 : 0) + (s1.short[i] ? 1 : 0) + (s2.short[i] ? 1 : 0) + (s6.short[i] ? 1 : 0) + (s8.short[i] ? 1 : 0) + (s4.short[i] ? 1 : 0) + (s11.short[i] ? 1 : 0) + (s12.short[i] ? 1 : 0) + (s13.short[i] ? 1 : 0)

                let lAccCnt = (s3.long[i] ? 1 : 0) + (s7.long[i] ? 1 : 0) + (s9.long[i] ? 1 : 0)
                let sAccCnt = (s3.short[i] ? 1 : 0) + (s7.short[i] ? 1 : 0) + (s9.short[i] ? 1 : 0)

                let newLH = (cL && lHist >= 2) || lAccCnt > 1
                let newSH = (cS && sHist >= 2) || sAccCnt > 1
                let twoL = cL && prevL
                let twoS = cS && prevS
                prevL = cL
                prevS = cS

                let prevTwoBear = i >= 2 && close[i - 1] < open[i - 1] && close[i - 2] < open[i - 2]
                let prevTwoBull = i >= 2 && close[i - 1] > open[i - 1] && close[i - 2] > open[i - 2]
                let sarAbove = (smoothVWAP[i].isFinite && close[i] > smoothVWAP[i]) || (parabolicSAR[i].isFinite && close[i] > parabolicSAR[i])
                let sarBelow = (smoothVWAP[i].isFinite && close[i] < smoothVWAP[i]) || (parabolicSAR[i].isFinite && close[i] < parabolicSAR[i])

                let lf = (sHist == 0) && filteredLongSignal[i] && bigBull[i] && sarAbove && (sCnt < 1) && longSignalFilterCommon[i] && !prevTwoBear
                let sf = (lHist == 0) && filteredShortSignal[i] && bigBear[i] && sarBelow && (lCnt < 1) && shortSignalFilterCommon[i] && !prevTwoBull

                longTwoConsecutiveFiltered[i] = lf && (twoL || newLH)
                shortTwoConsecutiveFiltered[i] = sf && (twoS || newSH)
            }
        }

        // Rebuild lf/sf arrays cleanly for downstream ultra-short & DT filters
        var longfilterSignal = [Bool](repeating: false, count: n)
        var shortfilterSignal = [Bool](repeating: false, count: n)
        for i in 0..<n {
            var lHist = 0, sHist = 0
            for k in 0..<5 where i - k >= 0 {
                if combinedLong[i - k] { lHist += 1 }
                if combinedShort[i - k] { sHist += 1 }
            }
            let lCnt = (s3.long[i] ? 1 : 0) + (s7.long[i] ? 1 : 0) + (s5.long[i] ? 1 : 0) + (s10.long[i] ? 1 : 0) + (s9.long[i] ? 1 : 0) + (s1.long[i] ? 1 : 0) + (s2.long[i] ? 1 : 0) + (s6.long[i] ? 1 : 0) + (s8.long[i] ? 1 : 0) + (s4.long[i] ? 1 : 0) + (s11.long[i] ? 1 : 0) + (s12.long[i] ? 1 : 0) + (s13.long[i] ? 1 : 0)
            let sCnt = (s3.short[i] ? 1 : 0) + (s7.short[i] ? 1 : 0) + (s5.short[i] ? 1 : 0) + (s10.short[i] ? 1 : 0) + (s9.short[i] ? 1 : 0) + (s1.short[i] ? 1 : 0) + (s2.short[i] ? 1 : 0) + (s6.short[i] ? 1 : 0) + (s8.short[i] ? 1 : 0) + (s4.short[i] ? 1 : 0) + (s11.short[i] ? 1 : 0) + (s12.short[i] ? 1 : 0) + (s13.short[i] ? 1 : 0)
            let prevTwoBear = i >= 2 && close[i - 1] < open[i - 1] && close[i - 2] < open[i - 2]
            let prevTwoBull = i >= 2 && close[i - 1] > open[i - 1] && close[i - 2] > open[i - 2]
            let sarAbove = (smoothVWAP[i].isFinite && close[i] > smoothVWAP[i]) || (parabolicSAR[i].isFinite && close[i] > parabolicSAR[i])
            let sarBelow = (smoothVWAP[i].isFinite && close[i] < smoothVWAP[i]) || (parabolicSAR[i].isFinite && close[i] < parabolicSAR[i])
            longfilterSignal[i] = (sHist == 0) && filteredLongSignal[i] && bigBull[i] && sarAbove && (sCnt < 1) && longSignalFilterCommon[i] && !prevTwoBear
            shortfilterSignal[i] = (lHist == 0) && filteredShortSignal[i] && bigBear[i] && sarBelow && (lCnt < 1) && shortSignalFilterCommon[i] && !prevTwoBull
        }

        // 5m KAMA consolidation filter (length=20)
        let kama5m = calcSelfPoweredKAMA(close: close, length: 20)
        var longSignalFilter = [Bool](repeating: false, count: n)
        var shortSignalFilter = [Bool](repeating: false, count: n)
        for i in 0..<n {
            let flat: Bool = {
                guard i > 0, kama5m[i].isFinite, kama5m[i - 1].isFinite, kama5m[i - 1] != 0 else { return false }
                let ratio = kama5m[i] / kama5m[i - 1]
                return ratio > 0.9995 && ratio < 1.0005
            }()
            longSignalFilter[i] = longTwoConsecutiveFiltered[i] && !flat
            shortSignalFilter[i] = shortTwoConsecutiveFiltered[i] && !flat
        }

        // Box-v6 precision + ultra-short + MACD + finalLongSignalTotal
        let bsLongHL = calcBarsSince(longTwoConsecutiveFiltered)
        let bsShortHL = calcBarsSince(shortTwoConsecutiveFiltered)
        let longBoxTemp = (0..<n).map { longEntryBox[$0] && bsLongHL[$0] >= 0 && bsLongHL[$0] <= 5 }
        let shortBoxTemp = (0..<n).map { shortEntryBox[$0] && bsShortHL[$0] >= 0 && bsShortHL[$0] <= 5 }
        let longBoxFinal = (0..<n).map { longBoxTemp[$0] && filteredLongSignal[$0] }
        let shortBoxFinal = (0..<n).map { shortBoxTemp[$0] && filteredShortSignal[$0] }

        let bsLongBoxTemp = calcBarsSince(longBoxTemp)
        let bsShortBoxTemp = calcBarsSince(shortBoxTemp)
        let longBoxShort5m = (0..<n).map { s13.long[$0] && bsLongBoxTemp[$0] >= 0 && bsLongBoxTemp[$0] <= lookbackBarsUltraShort && filteredLongSignal[$0] }
        let shortBoxShort5m = (0..<n).map { s13.short[$0] && bsShortBoxTemp[$0] >= 0 && bsShortBoxTemp[$0] <= lookbackBarsUltraShort && filteredShortSignal[$0] }

        let buyMacdNew = (0..<n).map { buySignalMacd[$0] && filteredLongSignal[$0] }
        let sellMacdNew = (0..<n).map { sellSignalMacd[$0] && filteredShortSignal[$0] }

        let crossOverSlowMacd = calcCrossover(close, slowMAMacd)
        let crossUnderSlowMacd = calcCrossunder(close, slowMAMacd)
        let crossSlowMacd = (0..<n).map { crossOverSlowMacd[$0] || crossUnderSlowMacd[$0] }
        let bsCrossSlow = calcBarsSince(crossSlowMacd)
        let blueSum2h = calcRollingSum(isBlueBarMacd, length: lookbackBarsUltraShort)

        var ultraShortLongLastNew = [Bool](repeating: false, count: n)
        var ultraShortShortLastNew = [Bool](repeating: false, count: n)
        for i in 0..<n {
            let crossedSlow = bsCrossSlow[i] >= 0 && bsCrossSlow[i] <= lookbackBarsUltraShort
            let blueOk = blueSum2h[i].isFinite && Int(blueSum2h[i]) <= 2
            ultraShortLongLastNew[i] = (longBoxFinal[i] || longBoxShort5m[i] || buyMacdNew[i]) && !hasRedMAInLast2h[i] && !crossedSlow && longfilterSignal[i] && blueOk
            ultraShortShortLastNew[i] = (shortBoxFinal[i] || shortBoxShort5m[i] || sellMacdNew[i]) && !hasGreenMAInLast2h[i] && !crossedSlow && shortfilterSignal[i] && blueOk
        }

        let ultraLPrev = [false] + Array(ultraShortLongLastNew.dropLast())
        let ultraSPrev = [false] + Array(ultraShortShortLastNew.dropLast())
        let bsUltraLPrev = calcBarsSince(ultraLPrev)
        let bsUltraSPrev = calcBarsSince(ultraSPrev)
        let finalLongSignalTotal = (0..<n).map { ultraShortLongLastNew[$0] && bsUltraLPrev[$0] >= 0 && bsUltraLPrev[$0] <= lookbackBarsUltraShort }
        let finalShortSignalTotal = (0..<n).map { ultraShortShortLastNew[$0] && bsUltraSPrev[$0] >= 0 && bsUltraSPrev[$0] <= lookbackBarsUltraShort }

        // MARK: 7. Steven PA System (SPA 9 + 1)
        let (spaPerfectLong, spaPerfectShort) = calcStevenPA(
            open: open, high: high, low: low, close: close,
            macdGlobal: macdGlobal, spaHtfEma: spaHtfEma
        )
        var spaProLong = [Bool](repeating: false, count: n)
        var spaProShort = [Bool](repeating: false, count: n)
        for i in 0..<n {
            let c24 = i >= bars24h ? close[i - bars24h] : close[i]
            let chg24 = c24 > 0 ? abs(close[i] - c24) / c24 * 100.0 : 0.0
            let volOk = chg24 <= 15.0
            spaProLong[i] = longTwoConsecutiveFiltered[i] && spaPerfectLong[i] && volOk
            spaProShort[i] = shortTwoConsecutiveFiltered[i] && spaPerfectShort[i] && volOk
        }

        // MARK: 8. DT Trading System + S/R Lines + Real Dan Ta
        let dt = calcDTSystem(
            open: open, high: high, low: low, close: close, volume: volume, timesSec: timesSec,
            vwapNew: vwapNew, macdGlobal: macdGlobal, signalGlobal: signalGlobal,
            adxPlusBox: adxPlusBox, adxMinusBox: adxMinusBox, adxBox: adxBox,
            longfilterSignal: longfilterSignal, shortfilterSignal: shortfilterSignal,
            longTwoConsecutiveFiltered: longTwoConsecutiveFiltered,
            shortTwoConsecutiveFiltered: shortTwoConsecutiveFiltered,
            bars30m: bars30mDT, showSR: settings.showSRLines
        )

        // MARK: 9. 18-Line Multi-Period VWAP + Aggregated Signals (🔥聚多 / 🔥聚空)
        let bsShort5m = calcBarsSince(shortSignalFilter)
        let bsLong5m = calcBarsSince(longSignalFilter)
        let bsShortDT = calcBarsSince(dt.shortSignal)
        let bsLongDT = calcBarsSince(dt.longSignal)
        let bsShortNorm = calcBarsSince(shortTwoConsecutiveFiltered)
        let bsLongNorm = calcBarsSince(longTwoConsecutiveFiltered)

        var noShort24h5m = [Bool](repeating: true, count: n)
        var noLong24h5m = [Bool](repeating: true, count: n)
        var noShort24h = [Bool](repeating: true, count: n)
        var noLong24h = [Bool](repeating: true, count: n)
        for i in 0..<n {
            let ns5 = bsShort5m[i] < 0 || bsShort5m[i] > lookbackBarsUltraShort24h
            let nl5 = bsLong5m[i] < 0 || bsLong5m[i] > lookbackBarsUltraShort24h
            let nsD = bsShortDT[i] < 0 || bsShortDT[i] > lookbackBarsUltraShort24h
            let nlD = bsLongDT[i] < 0 || bsLongDT[i] > lookbackBarsUltraShort24h
            let nsN = bsShortNorm[i] < 0 || bsShortNorm[i] > lookbackBarsUltraShort24h
            let nlN = bsLongNorm[i] < 0 || bsLongNorm[i] > lookbackBarsUltraShort24h
            noShort24h5m[i] = ns5
            noLong24h5m[i] = nl5
            noShort24h[i] = ns5 && nsD && nsN
            noLong24h[i] = nl5 && nlD && nlN
        }

        let aggLabels = calcAggregatedVWAPLabels(
            high: high, low: low, close: close, hl2: hl2, volume: volume,
            timesSec: timesSec, atr14: atr14Global,
            longSignalFilter: longSignalFilter, shortSignalFilter: shortSignalFilter,
            noShort24h5m: noShort24h5m, noLong24h5m: noLong24h5m,
            bars10min: bars10min, vwapMult: settings.vwapMult
        )

        // MARK: 10. Assemble All 7 Plotshape Layers
        var markers: [OrderSignalV3Marker] = []
        markers.reserveCapacity(128)

        for i in 0..<n {
            let t = timesSec[i]

            // 1) 高亮做多 / 做空 (tiny green / purple)
            if longTwoConsecutiveFiltered[i] {
                markers.append(OrderSignalV3Marker(
                    id: "hl_l_\(i)", barIndex: i, time: t, isBullish: true,
                    style: .triangleUp, size: .tiny, colorHex: 0x089981,
                    text: nil, textColorHex: 0xFFFFFF, title: "高亮做多信号"
                ))
            }
            if shortTwoConsecutiveFiltered[i] {
                markers.append(OrderSignalV3Marker(
                    id: "hl_s_\(i)", barIndex: i, time: t, isBullish: false,
                    style: .triangleDown, size: .tiny, colorHex: 0xA855F7,
                    text: nil, textColorHex: 0xFFFFFF, title: "高亮做空信号"
                ))
            }

            // 2) 过滤信号 - 普通过滤 (normal lime / red)
            if longSignalFilter[i] && noShort24h[i] {
                markers.append(OrderSignalV3Marker(
                    id: "flt_l_\(i)", barIndex: i, time: t, isBullish: true,
                    style: .triangleUp, size: .normal, colorHex: 0x22C55E,
                    text: nil, textColorHex: 0xFFFFFF, title: "▲ 过滤做多"
                ))
            }
            if shortSignalFilter[i] && noLong24h[i] {
                markers.append(OrderSignalV3Marker(
                    id: "flt_s_\(i)", barIndex: i, time: t, isBullish: false,
                    style: .triangleDown, size: .normal, colorHex: 0xF23645,
                    text: nil, textColorHex: 0xFFFFFF, title: "▼ 过滤做空"
                ))
            }

            // 3) 连续 dt 信号 (normal aqua / fuchsia + "连续-多/空")
            if dt.longConfirm[i] && noShort24h[i] {
                markers.append(OrderSignalV3Marker(
                    id: "dtc_l_\(i)", barIndex: i, time: t, isBullish: true,
                    style: .triangleUp, size: .normal, colorHex: 0x06B6D4,
                    text: "连续-多", textColorHex: 0xFFFFFF, title: "✅ 确认做多"
                ))
            }
            if dt.shortConfirm[i] && noLong24h[i] {
                markers.append(OrderSignalV3Marker(
                    id: "dtc_s_\(i)", barIndex: i, time: t, isBullish: false,
                    style: .triangleDown, size: .normal, colorHex: 0xEC4899,
                    text: "连续-空", textColorHex: 0xFFFFFF, title: "✅ 确认做空"
                ))
            }

            // 4) real_dan_ta 信号 (large labelup/down orange / purple + "Real多/空")
            if dt.realLong[i] && noShort24h[i] {
                markers.append(OrderSignalV3Marker(
                    id: "rdt_l_\(i)", barIndex: i, time: t, isBullish: true,
                    style: .labelUp, size: .large, colorHex: 0xFF9800,
                    text: "Real多", textColorHex: 0xFFFFFF, title: "real_dan_ta做多"
                ))
            }
            if dt.realShort[i] && noLong24h[i] {
                markers.append(OrderSignalV3Marker(
                    id: "rdt_s_\(i)", barIndex: i, time: t, isBullish: false,
                    style: .labelDown, size: .large, colorHex: 0xA855F7,
                    text: "Real空", textColorHex: 0xFFFFFF, title: "real_dan_ta做空"
                ))
            }

            // 5) SPA 完美信号 (large green / #8B0000 + "完美多/空")
            if spaProLong[i] && noShort24h[i] {
                markers.append(OrderSignalV3Marker(
                    id: "spa_l_\(i)", barIndex: i, time: t, isBullish: true,
                    style: .triangleUp, size: .large, colorHex: 0x089981,
                    text: "完美多", textColorHex: 0xFFFFFF, title: "完美做多【SPA过滤】"
                ))
            }
            if spaProShort[i] && noLong24h[i] {
                markers.append(OrderSignalV3Marker(
                    id: "spa_s_\(i)", barIndex: i, time: t, isBullish: false,
                    style: .triangleDown, size: .large, colorHex: 0x8B0000,
                    text: "完美空", textColorHex: 0xFFFFFF, title: "完美做空【SPA过滤】"
                ))
            }

            // 6) dt 信号 - btc 过滤 (small lime / red + "dt_多/空")
            if dt.longFinal[i] && noShort24h[i] {
                markers.append(OrderSignalV3Marker(
                    id: "dt_l_\(i)", barIndex: i, time: t, isBullish: true,
                    style: .triangleUp, size: .small, colorHex: 0x22C55E,
                    text: "dt_多", textColorHex: 0xFFFFFF, title: "▲ dt做多-btc"
                ))
            }
            if dt.shortFinal[i] && noLong24h[i] {
                markers.append(OrderSignalV3Marker(
                    id: "dt_s_\(i)", barIndex: i, time: t, isBullish: false,
                    style: .triangleDown, size: .small, colorHex: 0xF23645,
                    text: "dt_空", textColorHex: 0xFFFFFF, title: "▲ dt做空-btc"
                ))
            }

            // 7) 超短叠加信号 (normal blue / red)
            if finalLongSignalTotal[i] && noShort24h[i] {
                markers.append(OrderSignalV3Marker(
                    id: "ult_l_\(i)", barIndex: i, time: t, isBullish: true,
                    style: .triangleUp, size: .normal, colorHex: 0x2962FF,
                    text: nil, textColorHex: 0xFFFFFF, title: "超短做多信号"
                ))
            }
            if finalShortSignalTotal[i] && noLong24h[i] {
                markers.append(OrderSignalV3Marker(
                    id: "ult_s_\(i)", barIndex: i, time: t, isBullish: false,
                    style: .triangleDown, size: .normal, colorHex: 0xF23645,
                    text: nil, textColorHex: 0xFFFFFF, title: "超短做空信号"
                ))
            }
        }

        return OrderSignalV3Snapshot(
            fingerprint: fp,
            markers: markers,
            aggLabels: aggLabels,
            srLines: dt.srLines,
            oscBadge: oscBadge
        )
    }

    // MARK: - Resampling & Causal Multi-Timeframe Alignment

    static func resampleCandles(_ bars: [Candle], bucketSeconds: Double) -> [Candle] {
        guard !bars.isEmpty, bucketSeconds > 0 else { return [] }
        var out: [Candle] = []
        out.reserveCapacity(bars.count / 2 + 1)
        var curBucket = floor(bars[0].time / bucketSeconds) * bucketSeconds
        var o = bars[0].open, h = bars[0].high, l = bars[0].low, c = bars[0].close, v = bars[0].volume
        for i in 1..<bars.count {
            let b = bars[i]
            let bk = floor(b.time / bucketSeconds) * bucketSeconds
            if bk != curBucket {
                out.append(Candle(time: curBucket, open: o, high: h, low: l, close: c, volume: v))
                curBucket = bk
                o = b.open; h = b.high; l = b.low; c = b.close; v = b.volume
            } else {
                h = max(h, b.high)
                l = min(l, b.low)
                c = b.close
                v += b.volume
            }
        }
        out.append(Candle(time: curBucket, open: o, high: h, low: l, close: c, volume: v))
        return out
    }

    /// Causal step-forward alignment matching `request.security(..., barmerge.gaps_off)`.
    private static func alignSeries(
        mainTimes: [Double],
        mainPeriodSec: Double,
        refTimes: [Double],
        refPeriodSec: Double,
        values: [Double]
    ) -> [Double] {
        let n = mainTimes.count
        var out = [Double](repeating: .nan, count: n)
        guard !refTimes.isEmpty, refTimes.count == values.count else { return out }
        var j = 0
        let m = refTimes.count
        for i in 0..<n {
            // Match bars whose close is <= main bar close (or start <= main start for higher TF)
            let targetEnd = mainTimes[i] + mainPeriodSec
            while j + 1 < m && (refTimes[j + 1] + min(refPeriodSec, mainPeriodSec)) <= targetEnd {
                j += 1
            }
            if refTimes[j] <= targetEnd {
                out[i] = values[j]
            }
        }
        return out
    }

    // MARK: - Sub-Signal Implementations (1..13)

    private struct SignalPair {
        let long: [Bool]
        let short: [Bool]
    }

    // Signal 1: Quatro SMA
    private static func calcQuatroSMA(close: [Double], volume: [Double]) -> SignalPair {
        let n = close.count
        let volSma = calcSMA(volume, length: 40)
        let sma1 = calcSMA(close, length: 4)
        let sma2 = calcSMA(close, length: 16)
        let sma3 = calcSMA(close, length: 32)
        let smaLong = calcSMA(close, length: 200)
        var longOut = [Bool](repeating: false, count: n)
        var shortOut = [Bool](repeating: false, count: n)
        var inLong = false, inShort = false
        for i in 0..<n {
            let volCond = volSma[i].isFinite && volume[i] > volSma[i] * 2.5
            let bull = sma1[i] > sma2[i] && sma2[i] > sma3[i]
            let bear = sma1[i] < sma2[i] && sma2[i] < sma3[i]
            let lCond = bull && close[i] > smaLong[i] && volCond
            let sCond = bear && close[i] < smaLong[i] && volCond
            let lSig = lCond && !inLong && !inShort
            let sSig = sCond && !inLong && !inShort
            if lSig { inLong = true; inShort = false }
            if sSig { inLong = false; inShort = true }
            if bear && close[i] > smaLong[i] && inLong { inLong = false }
            if bull && close[i] < smaLong[i] && inShort { inShort = false }
            longOut[i] = lSig
            shortOut[i] = sSig
        }
        return SignalPair(long: longOut, short: shortOut)
    }

    // Signal 2: Wizard
    private static func calcWizard(
        open: [Double], high: [Double], low: [Double], close: [Double],
        volume: [Double], hlc3: [Double], timesMs: [Double]
    ) -> SignalPair {
        let n = close.count
        let (diP, diM, adx) = calcADXWilder(high: high, low: low, close: close, length: 18)
        let rsi3 = calcRSI(low, length: 35)
        let hlc3Chg = calcChange(hlc3, length: 1)
        let mfiUpSrc = (0..<n).map { i in (hlc3Chg[i].isFinite && hlc3Chg[i] > 0) ? volume[i] * hlc3[i] : 0.0 }
        let mfiDnSrc = (0..<n).map { i in (hlc3Chg[i].isFinite && hlc3Chg[i] < 0) ? volume[i] * hlc3[i] : 0.0 }
        let mfiUp = calcRollingSum(mfiUpSrc, length: 58)
        let mfiDn = calcRollingSum(mfiDnSrc, length: 58)
        let psar = calcSAR(high: high, low: low, start: 0.007, inc: 0.018, maxVal: 0.05)
        let lo13 = calcLowest(low, length: 13)
        let hi13 = calcHighest(high, length: 13)
        let basis13 = (0..<n).map { (hi13[$0] + lo13[$0]) * 0.5 }
        let rsi1 = calcHMA(calcRSI(close, length: 56), length: 40)
        let rsi2 = rsi1.map { $0 - 50.0 }
        let emaRsi2 = calcEMA(rsi2, length: 9)
        let emaEmaRsi2 = calcEMA(emaRsi2, length: 9)
        let dema1 = (0..<n).map { 2.0 * emaRsi2[$0] - emaEmaRsi2[$0] }
        let obv = calcOBV(close: close, volume: volume)
        let e1Obv = calcEMA(obv, length: 30)
        let e2Obv = calcEMA(obv, length: 12)
        let vwma72 = calcVWMA(close, volume: volume, length: 72)

        // Adaptive CMA/CTS range filter (len=22, mult=3)
        let var22 = calcVariance(close, length: 22).map { $0 * 3.0 }
        let sma22 = calcSMA(close, length: 22)
        var cma = [Double](repeating: 0, count: n)
        var cts = [Double](repeating: 0, count: n)
        for i in 0..<n {
            let prevCma = i > 0 ? cma[i - 1] : 0.0
            let prevCts = i > 0 ? cts[i - 1] : 0.0
            let d1 = sma22[i].isFinite ? (sma22[i] - prevCma) : 0.0
            let d2 = close[i] - prevCts
            let secma = d1 * d1
            let sects = d2 * d2
            let ka = (var22[i].isFinite && var22[i] < secma && secma > 0) ? (1.0 - var22[i] / secma) : 0.0
            let kb = (var22[i].isFinite && var22[i] < sects && sects > 0) ? (1.0 - var22[i] / sects) : 0.0
            let baseCma = i > 0 && cma[i - 1].isFinite ? cma[i - 1] : close[i]
            let baseCts = i > 0 && cts[i - 1].isFinite ? cts[i - 1] : close[i]
            cma[i] = sma22[i].isFinite ? (ka * sma22[i] + (1.0 - ka) * baseCma) : baseCma
            cts[i] = kb * close[i] + (1.0 - kb) * baseCts
        }

        // Heikin-Ashi scalping
        var haO = [Double](repeating: .nan, count: n)
        var haH = [Double](repeating: .nan, count: n)
        var haL = [Double](repeating: .nan, count: n)
        var haC = [Double](repeating: .nan, count: n)
        for i in 0..<n {
            haC[i] = (open[i] + high[i] + low[i] + close[i]) * 0.25
            haO[i] = i == 0 ? (open[i] + close[i]) * 0.5 : (haO[i - 1] + haC[i - 1]) * 0.5
            haH[i] = max(high[i], max(haO[i], haC[i]))
            haL[i] = min(low[i], min(haO[i], haC[i]))
        }
        let fastEma = calcEMA(haC, length: 10)
        let medEma = calcEMA(haC, length: 120)
        let pacC = calcEMA(haC, length: 6)
        let pacL = calcEMA(haL, length: 6)
        let pacU = calcEMA(haUOrHigh: haH, length: 6)
        let bsBelowPac = calcBarsSince((0..<n).map { haC[$0] < pacC[$0] })
        let bsAbovePac = calcBarsSince((0..<n).map { haC[$0] > pacC[$0] })

        var longCond = [Bool](repeating: false, count: n)
        var shortCond = [Bool](repeating: false, count: n)
        var tradeDir = 0

        for i in 0..<n {
            let lAdx = diP[i] > diM[i] && adx[i] > 7.0
            let sAdx = diP[i] < diM[i] && adx[i] > 7.0
            let lRsi = rsi3[i].isFinite && rsi3[i] < 70.0
            let sRsi = rsi3[i].isFinite && rsi3[i] > 30.0
            let mf = (mfiDn[i] == 0) ? 100.0 : ((mfiUp[i] == 0) ? 0.0 : 100.0 - 100.0 / (1.0 + mfiUp[i] / mfiDn[i]))
            let mfiVal = (mf - 50.0) * 3.0
            let lMfi = mfiVal > 10.0, sMfi = mfiVal < -10.0

            // JMA non-repainting shift by 1 bar matching `inp[0][1]` on historical bars
            let src0 = i >= 1 ? hlc3[i - 1] : Double.nan
            let src0Lag = i >= 23 ? hlc3[i - 23] : Double.nan
            let jsa = (src0 + src0Lag) * 0.5
            let lJma = src0.isFinite && jsa.isFinite && src0 > jsa
            let sJma = src0.isFinite && jsa.isFinite && src0 < jsa

            let lSar = psar[i].isFinite && psar[i] < close[i]
            let sSar = psar[i].isFinite && psar[i] >= close[i]

            let orange = i >= 12 ? basis13[i - 12] : Double.nan
            let purple = i >= 1 ? basis13[i - 1] : Double.nan
            let lInd = purple > orange, sInd = purple < orange

            let ml1 = i >= 1 && (e1Obv[i] > e1Obv[i - 1] || e2Obv[i] > e2Obv[i - 1])
            let ms1 = i >= 1 && (e1Obv[i] < e1Obv[i - 1] || e2Obv[i] < e2Obv[i - 1])
            let lMom = ml1 && dema1[i] > 0
            let sMom = ms1 && dema1[i] < 0

            let maSpd = (i >= 1 && vwma72[i].isFinite && vwma72[i - 1].isFinite && vwma72[i - 1] != 0) ? (vwma72[i] / vwma72[i - 1] - 1.0) * 100.0 : 0.0
            let lSma = maSpd > 0, sSma = maSpd < 0
            let lRng = cts[i] > cma[i], sRng = cts[i] < cma[i]

            let trendDir = (fastEma[i] > medEma[i] && pacL[i] > medEma[i]) ? 1 : ((fastEma[i] < medEma[i] && pacU[i] < medEma[i]) ? -1 : 0)
            let pacExitU = haO[i] < pacU[i] && haC[i] > pacU[i] && bsBelowPac[i] >= 0 && bsBelowPac[i] <= 5
            let pacExitL = haO[i] > pacL[i] && haC[i] < pacL[i] && bsAbovePac[i] >= 0 && bsAbovePac[i] <= 5
            let prevTradeDir = tradeDir
            if tradeDir == 1 && haC[i] < pacC[i] { tradeDir = 0 }
            else if tradeDir == -1 && haC[i] > pacC[i] { tradeDir = 0 }
            else if tradeDir == 0 && trendDir == 1 && pacExitU { tradeDir = 1 }
            else if tradeDir == 0 && trendDir == -1 && pacExitL { tradeDir = -1 }

            let lScalp = prevTradeDir == 0 && tradeDir == 1
            let sScalp = prevTradeDir == 0 && tradeDir == -1

            let lBasic = lAdx && lRsi && lMfi && lJma && lSar && lInd && lMom && lSma && lRng
            let sBasic = sAdx && sRsi && sMfi && sJma && sSar && sInd && sMom && sSma && sRng
            longCond[i] = lBasic || (lScalp && lAdx)
            shortCond[i] = sBasic || (sScalp && sAdx)
        }

        // State machine + TP reset
        var longOut = [Bool](repeating: false, count: n)
        var shortOut = [Bool](repeating: false, count: n)
        var condIniL = 0, condIniS = 0
        var sumL = 0.0, sumS = 0.0, posPrice = 0.0
        var nLongs = 0, nShorts = 0
        var lastLongT = Double.nan, lastShortT = Double.nan
        var lastLongTpT = Double.nan, lastShortTpT = Double.nan
        var lastOpenL = Double.nan, lastOpenS = Double.nan

        for i in 1..<n {
            let prevCondIniL = condIniL
            let prevCondIniS = condIniS
            if longCond[i - 1] { condIniL = 1; condIniS = 1 }
            else if shortCond[i - 1] { condIniL = -1; condIniS = -1 }

            let lSig = longCond[i - 1] && prevCondIniL == -1
            let sSig = shortCond[i - 1] && prevCondIniS == 1
            longOut[i] = lSig
            shortOut[i] = sSig

            if lSig { lastOpenL = close[i - 1]; lastLongT = timesMs[i] }
            if sSig { lastOpenS = close[i - 1]; lastShortT = timesMs[i] }
            let inLong = lastLongT.isFinite && (!lastShortT.isFinite || lastLongT > lastShortT)
            let inShort = lastShortT.isFinite && (!lastLongT.isFinite || lastShortT > lastLongT)

            if lSig { nLongs += 1; nShorts = 0; sumL += (lastOpenL.isFinite ? lastOpenL : 0); sumS = 0 }
            if sSig { nLongs = 0; nShorts += 1; sumS += (lastOpenS.isFinite ? lastOpenS : 0); sumL = 0 }
            if lSig && nLongs > 0 { posPrice = sumL / Double(nLongs) }
            else if sSig && nShorts > 0 { posPrice = sumS / Double(nShorts) }

            let tpL = (nLongs > 1 ? 1.1 / Double(nLongs) : 1.1) / 100.0
            let tpS = (nShorts > 1 ? 1.1 / Double(nShorts) : 1.1) / 100.0
            let lTp = posPrice > 0 && high[i] > posPrice * (1.0 + tpL) && inLong
            let sTp = posPrice > 0 && low[i] < posPrice * (1.0 - tpS) && inShort
            let prevLTpT = lastLongTpT.isFinite ? lastLongTpT : 0.0
            let prevSTpT = lastShortTpT.isFinite ? lastShortTpT : 0.0
            if lTp { lastLongTpT = timesMs[i] }
            if sTp { lastShortTpT = timesMs[i] }
            if lTp && lastLongT.isFinite && lastLongT > prevLTpT {
                condIniL = -1; sumL = 0; nLongs = 0
            }
            if sTp && lastShortT.isFinite && lastShortT > prevSTpT {
                condIniS = 1; sumS = 0; nShorts = 0
            }
        }
        return SignalPair(long: longOut, short: shortOut)
    }

    // Signal 3: Pyramid (default ADX=MASANAKAMURA, maType=SMA, mav=WMA)
    private static func calcPyramid(
        close: [Double], volume: [Double],
        diPlusM: [Double], diMinusM: [Double], adxM: [Double]
    ) -> SignalPair {
        let n = close.count
        let rsi3 = calcRSI(close, length: 29)
        let maVol = calcSMA(volume, length: 54)
        let var30 = calcVariance(close, length: 30).map { $0 * 0.5 }
        let sma30 = calcSMA(close, length: 30)
        var cma = [Double](repeating: 0, count: n)
        var cts = [Double](repeating: 0, count: n)
        for i in 0..<n {
            let pCma = i > 0 ? cma[i - 1] : 0.0
            let pCts = i > 0 ? cts[i - 1] : 0.0
            let d1 = sma30[i].isFinite ? (sma30[i] - pCma) : 0.0
            let d2 = close[i] - pCts
            let s1 = d1 * d1, s2 = d2 * d2
            let ka = (var30[i].isFinite && var30[i] < s1 && s1 > 0) ? (1.0 - var30[i] / s1) : 0.0
            let kb = (var30[i].isFinite && var30[i] < s2 && s2 > 0) ? (1.0 - var30[i] / s2) : 0.0
            let b1 = i > 0 && cma[i - 1].isFinite ? cma[i - 1] : close[i]
            let b2 = i > 0 && cts[i - 1].isFinite ? cts[i - 1] : close[i]
            cma[i] = sma30[i].isFinite ? (ka * sma30[i] + (1.0 - ka) * b1) : b1
            cts[i] = kb * close[i] + (1.0 - kb) * b2
        }
        let ma5 = calcSMA(close, length: 5)
        let ma12 = calcWMA(close, length: 11)
        let ma26 = calcWMA(close, length: 27)
        let src2 = (0..<n).map { ma12[$0] - ma26[$0] }
        let matr = calcWMA(src2, length: 17)
        var lOut = [Bool](repeating: false, count: n)
        var sOut = [Bool](repeating: false, count: n)
        for i in 0..<n {
            let volOk = maVol[i].isFinite && volume[i] > 1.2 * maVol[i]
            lOut[i] = diPlusM[i] > diMinusM[i] && adxM[i] > 14.0 && rsi3[i] < 70.0 && volOk && cts[i] > cma[i] && ma5[i] > sma30[i] && src2[i] > matr[i]
            sOut[i] = diPlusM[i] < diMinusM[i] && adxM[i] > 14.0 && rsi3[i] > 30.0 && volOk && cma[i] > cts[i] && ma5[i] < sma30[i] && src2[i] < matr[i]
        }
        return SignalPair(long: lOut, short: sOut)
    }

    // Signal 4: Range Filter
    private static func calcRangeFilterSignal(close: [Double], per: Int, mult: Double) -> SignalPair {
        let n = close.count
        let (_, filt, upw, dnw) = calcRangeFilterCore(close, per: per, mult: mult)
        var lOut = [Bool](repeating: false, count: n)
        var sOut = [Bool](repeating: false, count: n)
        var condIni = 0
        for i in 1..<n {
            let risingOrFalling = close[i] != close[i - 1]
            let lCond = close[i] > filt[i] && risingOrFalling && upw[i] > 0
            let sCond = close[i] < filt[i] && risingOrFalling && dnw[i] > 0
            let prev = condIni
            if lCond { condIni = 1 } else if sCond { condIni = -1 }
            lOut[i] = lCond && prev == -1
            sOut[i] = sCond && prev == 1
        }
        return SignalPair(long: lOut, short: sOut)
    }

    // Signal 5: Monster
    private static func calcMonster(close: [Double], rsiGlobal: [Double]) -> SignalPair {
        let n = close.count
        let pkama = calcSelfPoweredKAMA(close: close, length: 40)
        let sma200 = calcSMA(close, length: 200)
        var lOut = [Bool](repeating: false, count: n)
        var sOut = [Bool](repeating: false, count: n)
        var lastBar = -1000
        for i in 1..<n {
            let canEnter = (i - lastBar) >= 3
            let bull = pkama[i].isFinite && pkama[i - 1].isFinite && pkama[i] > pkama[i - 1]
            let bear = pkama[i].isFinite && pkama[i - 1].isFinite && pkama[i] < pkama[i - 1]
            let lSig = rsiGlobal[i] > 70.0 && close[i] > sma200[i] && bull && canEnter
            let sSig = rsiGlobal[i] < 30.0 && close[i] < sma200[i] && bear && canEnter
            if lSig || sSig { lastBar = i }
            lOut[i] = lSig
            sOut[i] = sSig
        }
        return SignalPair(long: lOut, short: sOut)
    }

    // Signal 6: UT Bot
    private static func calcUTBot(
        high: [Double], low: [Double], close: [Double], volume: [Double],
        rsiGlobal: [Double], ema60m: [Double]
    ) -> SignalPair {
        let n = close.count
        let atr10 = calcRMA(calcTR(high: high, low: low, close: close), length: 10)
        let ema100 = calcEMA(close, length: 100)
        let volMa20 = calcSMA(volume, length: 20)
        var trail = [Double](repeating: 0, count: n)
        for i in 0..<n {
            let nLoss = atr10[i].isFinite ? 3.0 * atr10[i] : 0.0
            let prev = i > 0 ? trail[i - 1] : 0.0
            let prevSrc = i > 0 ? close[i - 1] : close[i]
            if close[i] > prev && prevSrc > prev {
                trail[i] = max(prev, close[i] - nLoss)
            } else if close[i] < prev && prevSrc < prev {
                trail[i] = min(prev, close[i] + nLoss)
            } else {
                trail[i] = close[i] > prev ? (close[i] - nLoss) : (close[i] + nLoss)
            }
        }
        let crossUp = calcCrossover(close, trail)
        let crossDn = calcCrossunder(trail, close) // matches Pine `ta.crossunder(xATRTrailingStop_UT, ema1_UT)`
        var lOut = [Bool](repeating: false, count: n)
        var sOut = [Bool](repeating: false, count: n)
        for i in 0..<n {
            let rsiOk = rsiGlobal[i] > 30.0 && rsiGlobal[i] < 70.0
            let volOk = volMa20[i].isFinite && volume[i] > volMa20[i]
            lOut[i] = close[i] > ema100[i] && close[i] > trail[i] && close[i] > ema60m[i] && crossUp[i] && rsiOk && volOk
            sOut[i] = close[i] < ema100[i] && close[i] < trail[i] && close[i] < ema60m[i] && crossDn[i] && rsiOk && volOk
        }
        return SignalPair(long: lOut, short: sOut)
    }

    // Signal 7: Gua Shu
    private static func calcGuaShu(
        close: [Double], sslBox: [Double], qqeUp: [Bool], qqeDn: [Bool],
        forceUp: [Bool], forceDn: [Bool], adxBox: [Double], dow: [Int],
        crossUpBl: [Bool], crossDnBh: [Bool]
    ) -> SignalPair {
        let n = close.count
        var lOut = [Bool](repeating: false, count: n)
        var sOut = [Bool](repeating: false, count: n)
        for i in 0..<n {
            let wkOk = (dow[i] != 5 && dow[i] != 6) || (adxBox[i].isFinite && adxBox[i] > 50.0)
            lOut[i] = (close[i] > sslBox[i] && qqeUp[i] && !forceDn[i] && wkOk) || (close[i] > sslBox[i] && crossUpBl[i])
            sOut[i] = (close[i] < sslBox[i] && qqeDn[i] && !forceUp[i] && wkOk) || (close[i] < sslBox[i] && crossDnBh[i])
        }
        return SignalPair(long: lOut, short: sOut)
    }

    // Signal 8: Crude
    private static func calcCrude(open: [Double], high: [Double], low: [Double], close: [Double]) -> SignalPair {
        let n = close.count
        let sma70 = calcSMA(close, length: 70)
        let closeLag1 = [Double.nan] + Array(close.dropLast())
        let lowLag1 = [Double.nan] + Array(low.dropLast())
        let cu = calcCrossover(closeLag1, sma70)
        let cd = calcCrossunder(lowLag1, sma70)
        var lOut = [Bool](repeating: false, count: n)
        var sOut = [Bool](repeating: false, count: n)
        for i in 1..<n {
            lOut[i] = cu[i] && close[i - 1] > open[i - 1] && high[i] > high[i - 1] && open[i] < close[i]
            sOut[i] = cd[i] && close[i - 1] < open[i - 1] && low[i] < low[i - 1] && open[i] > close[i]
        }
        return SignalPair(long: lOut, short: sOut)
    }

    // Signal 9: ETH Modify
    private static func calcEthModify(
        open: [Double], high: [Double], low: [Double], close: [Double],
        volume: [Double], hlc3: [Double], hl2: [Double]
    ) -> SignalPair {
        let n = close.count
        let t3v1 = calcT3(hlc3, length: 3, a1: 0.1)
        let t3v2 = calcT3(hl2, length: 3, a1: 0.1)
        let (sr1, f1, up1, dn1) = calcRangeFilterCore(hlc3, per: 28, mult: 2.8)
        let (_, _, up2, dn2) = calcRangeFilterCore(hl2, per: 28, mult: 2.8)
        let (diP, diM, adx) = calcADXWilder(high: high, low: low, close: close, length: 9)
        let sar = calcSAR(high: high, low: low, start: 0.22, inc: 0.2, maxVal: 0.12)
        let rsi = calcRSI(hlc3, length: 13)
        let (_, _, hist) = calcMACD(hlc3, fast: 3, slow: 16, signal: 8)
        let volSma30 = calcSMA(volume, length: 30)

        var lCond = [Bool](repeating: false, count: n)
        var sCond = [Bool](repeating: false, count: n)
        for i in 1..<n {
            let hband = f1[i] + sr1[i]
            let lband = f1[i] - sr1[i]
            let t3Up = (t3v1[i] > t3v1[i - 1]) || (t3v2[i] > t3v2[i - 1])
            let t3Dn = (t3v1[i] < t3v1[i - 1]) || (t3v2[i] < t3v2[i - 1])
            let volOk = volSma30[i].isFinite && volume[i] > volSma30[i] * 0.5
            lCond[i] = ((high[i] > hband && up1[i] > 0) || (high[i] > hband && up2[i] > 0)) && (diP[i] > diM[i] && adx[i] > 10.0) && (sar[i] < close[i]) && t3Up && (rsi[i] > 52.0) && (hist[i] > 0) && volOk
            sCond[i] = ((low[i] < lband && dn1[i] > 0) || (low[i] < lband && dn2[i] > 0)) && (diP[i] < diM[i] && adx[i] > 10.0) && (sar[i] > close[i]) && t3Dn && (rsi[i] < 52.0) && (hist[i] < 0) && volOk
        }

        var lOut = [Bool](repeating: false, count: n)
        var sOut = [Bool](repeating: false, count: n)
        var condIniL = 0, condIniS = 0
        for i in 1..<n {
            let pL = condIniL, pS = condIniS
            if lCond[i - 1] { condIniL = 1; condIniS = 1 }
            else if sCond[i - 1] { condIniL = -1; condIniS = -1 }
            lOut[i] = lCond[i - 1] && pL == -1
            sOut[i] = sCond[i - 1] && pS == 1
        }
        return SignalPair(long: lOut, short: sOut)
    }

    // Signal 10: UAlgo
    private static func calcUAlgo(open: [Double], high: [Double], low: [Double], close: [Double], hl2: [Double]) -> SignalPair {
        let n = close.count
        let atr = calcRMA(calcTR(high: high, low: low, close: close), length: 14)
        var up = [Double](repeating: .nan, count: n)
        var dn = [Double](repeating: .nan, count: n)
        var trend = [Int](repeating: 1, count: n)
        var lOut = [Bool](repeating: false, count: n)
        var sOut = [Bool](repeating: false, count: n)
        var pos = 0
        var entryL = Double.nan, entryS = Double.nan
        let slPct = 0.02

        for i in 0..<n {
            let a = atr[i].isFinite ? atr[i] : 0.0
            let rawUp = hl2[i] - 2.0 * a
            let rawDn = hl2[i] + 2.0 * a
            let up1 = (i > 0 && up[i - 1].isFinite) ? up[i - 1] : rawUp
            let dn1 = (i > 0 && dn[i - 1].isFinite) ? dn[i - 1] : rawDn
            up[i] = (i > 0 && close[i - 1] > up1) ? max(rawUp, up1) : rawUp
            dn[i] = (i > 0 && close[i - 1] < dn1) ? min(rawDn, dn1) : rawDn

            let prevTrend = i > 0 ? trend[i - 1] : 1
            if prevTrend == -1 && close[i] > dn1 { trend[i] = 1 }
            else if prevTrend == 1 && close[i] < up1 { trend[i] = -1 }
            else { trend[i] = prevTrend }

            let buySig = trend[i] == 1 && prevTrend == -1
            let sellSig = trend[i] == -1 && prevTrend == 1
            let prevPos = pos
            if buySig { pos = 1 } else if sellSig { pos = -1 }

            let lCond = buySig && prevPos != 1
            let sCond = sellSig && prevPos != -1
            lOut[i] = lCond
            sOut[i] = sCond
            if lCond { entryL = close[i] }
            if sCond { entryS = close[i] }

            let lSl = entryL.isFinite && low[i] < entryL * (1.0 - slPct) && prevPos == 1
            let sSl = entryS.isFinite && high[i] > entryS * (1.0 + slPct) && prevPos == -1
            let lTp = entryL.isFinite && high[i] > entryL * (1.0 + slPct * 3.0) && prevPos == 1
            let sTp = entryS.isFinite && low[i] < entryS * (1.0 - slPct * 3.0) && prevPos == -1
            if lSl || sSl || lTp || sTp { pos = 0 }
        }
        return SignalPair(long: lOut, short: sOut)
    }

    // Signal 11: Smart Money (pivot 20/20 break)
    private static func calcSmartMoney(high: [Double], low: [Double]) -> SignalPair {
        let n = high.count
        let ph = calcPivotHigh(high, left: 20, right: 20)
        let pl = calcPivotLow(low, left: 20, right: 20)
        var lOut = [Bool](repeating: false, count: n)
        var sOut = [Bool](repeating: false, count: n)
        var updH = Double.nan, updL = Double.nan
        var phAct = false, plAct = false
        for i in 0..<n {
            if ph[i].isFinite { updH = ph[i]; phAct = true }
            if pl[i].isFinite { updL = pl[i]; plAct = true }
            if phAct && high[i] > updH { lOut[i] = true; phAct = false }
            if plAct && low[i] < updL { sOut[i] = true; plAct = false }
        }
        return SignalPair(long: lOut, short: sOut)
    }

    // Signal 12: XO Signal (EMA12 vs EMA25)
    private static func calcXO(close: [Double]) -> SignalPair {
        let n = close.count
        let f = calcEMA(close, length: 12)
        let s = calcEMA(close, length: 25)
        var lOut = [Bool](repeating: false, count: n)
        var sOut = [Bool](repeating: false, count: n)
        var cntB = 0, cntS = 0
        var prevB = false, prevS = false
        for i in 0..<n {
            let buy = f[i] > s[i]
            let sell = f[i] < s[i]
            if buy { cntB += 1; cntS = 0 }
            else if sell { cntS += 1; cntB = 0 }
            lOut[i] = cntB == 1 && cntS == 0 && buy && !prevB
            sOut[i] = cntS == 1 && cntB == 0 && sell && !prevS
            prevB = buy; prevS = sell
        }
        return SignalPair(long: lOut, short: sOut)
    }

    // Signal 13: Three-period RSI
    private static func calcThreePeriodRSI(close: [Double]) -> SignalPair {
        let rsi14 = calcSMA(calcRSI(close, length: 14), length: 2)
        let sma14 = calcSMA(rsi14, length: 14)
        let rsi21 = calcSMA(calcRSI(close, length: 21), length: 2)
        let sma55 = calcSMA(rsi21, length: 55)
        let l1 = calcCrossover(rsi14, sma14)
        let s1 = calcCrossunder(rsi14, sma14)
        let l2 = calcCrossover(rsi21, sma55)
        let s2 = calcCrossunder(rsi21, sma55)
        return SignalPair(
            long: (0..<close.count).map { l1[$0] || l2[$0] },
            short: (0..<close.count).map { s1[$0] || s2[$0] }
        )
    }

    // MARK: - Steven PA System (Al Brooks 9 + 1)

    private static func calcStevenPA(
        open: [Double], high: [Double], low: [Double], close: [Double],
        macdGlobal: [Double], spaHtfEma: [Double]
    ) -> ([Bool], [Bool]) {
        let n = close.count
        let (diP, diM, adx) = calcDMI(high: high, low: low, close: close, diLen: 14, adxSmooth: 14)
        let tr = calcTR(high: high, low: low, close: close)
        let sumTr14 = calcRollingSum(tr, length: 14)
        let hh14 = calcHighest(high, length: 14)
        let ll14 = calcLowest(low, length: 14)
        let log14 = log10(14.0)
        let ma20 = calcSMA(close, length: 20)
        let swHi = calcPivotHigh(high, left: 5, right: 3)
        let swLo = calcPivotLow(low, left: 5, right: 3)

        var perfectLong = [Bool](repeating: false, count: n)
        var perfectShort = [Bool](repeating: false, count: n)

        var sh1 = Double.nan, sh2 = Double.nan, sl1 = Double.nan, sl2 = Double.nan
        var bullPushTop = Double.nan, bullPbLow = Double.nan
        var bullPbBars = 0, inBullPb = false
        var bearPushBot = Double.nan, bearPbHigh = Double.nan
        var bearPbBars = 0, inBearPb = false
        var bullPushCnt = 0, bearPushCnt = 0
        var bull3Warn = 0, bear3Warn = 0
        var lastPriceHi = Double.nan, lastMacdHi = Double.nan
        var lastPriceLo = Double.nan, lastMacdLo = Double.nan

        func bodyPct(_ i: Int) -> Double {
            let r = high[i] - low[i]
            return r > 0 ? abs(close[i] - open[i]) / r * 100.0 : 0.0
        }
        func confirmBull(_ i: Int, minB: Double) -> Bool {
            close[i] > open[i] && bodyPct(i) >= minB && (close[i] - low[i]) > (high[i] - low[i]) * 0.5
        }
        func confirmBear(_ i: Int, minB: Double) -> Bool {
            close[i] < open[i] && bodyPct(i) >= minB && (high[i] - close[i]) > (high[i] - low[i]) * 0.5
        }

        for i in 0..<n {
            let r14 = hh14[i] - ll14[i]
            let chop = (r14.isFinite && r14 > 0 && sumTr14[i].isFinite && sumTr14[i] > 0) ? (log10(sumTr14[i] / r14) / log14 * 100.0) : 100.0
            let slope = (i >= 5 && ma20[i].isFinite && ma20[i - 5].isFinite && ma20[i - 5] != 0) ? ((ma20[i] - ma20[i - 5]) / ma20[i - 5] * 100.0) : 0.0
            let isChop = chop > 61.8 || !(adx[i].isFinite && adx[i] >= 20.0)
            let isBull = diP[i] > diM[i] && close[i] > ma20[i]
            let isBear = diM[i] > diP[i] && close[i] < ma20[i]
            let isChan = !isChop && abs(slope) < 0.1
            let mktState = isChop ? 0 : (isChan ? 2 : (isBull ? 1 : (isBear ? -1 : 0)))

            if swHi[i].isFinite {
                sh2 = sh1; sh1 = swHi[i]
                lastPriceHi = swHi[i]
                lastMacdHi = i >= 3 ? macdGlobal[i - 3] : Double.nan
            }
            if swLo[i].isFinite {
                sl2 = sl1; sl1 = swLo[i]
                lastPriceLo = swLo[i]
                lastMacdLo = i >= 3 ? macdGlobal[i - 3] : Double.nan
            }

            let bullStruct = sh1.isFinite && sh2.isFinite && sl1.isFinite && sl2.isFinite && sh1 > sh2 && sl1 > sl2
            let bearStruct = sh1.isFinite && sh2.isFinite && sl1.isFinite && sl2.isFinite && sh1 < sh2 && sl1 < sl2

            let prevInBullPb = inBullPb
            let prevInBearPb = inBearPb
            if i > 0 {
                if mktState == 1 || bullStruct {
                    if close[i] > ma20[i] && close[i] >= close[i - 1] {
                        if inBullPb { inBullPb = false }
                        bullPushTop = max(bullPushTop.isFinite ? bullPushTop : close[i], high[i])
                        bullPbBars = 0
                    } else if close[i] < close[i - 1] && bullPushTop.isFinite {
                        if !inBullPb { inBullPb = true; bullPbLow = low[i] }
                        else { bullPbLow = min(bullPbLow, low[i]) }
                        bullPbBars += 1
                    }
                }
                if mktState == -1 || bearStruct {
                    if close[i] < ma20[i] && close[i] <= close[i - 1] {
                        if inBearPb { inBearPb = false }
                        bearPushBot = min(bearPushBot.isFinite ? bearPushBot : close[i], low[i])
                        bearPbBars = 0
                    } else if close[i] > close[i - 1] && bearPushBot.isFinite {
                        if !inBearPb { inBearPb = true; bearPbHigh = high[i] }
                        else { bearPbHigh = max(bearPbHigh, high[i]) }
                        bearPbBars += 1
                    }
                }
            }

            let prevBullPushCnt = bullPushCnt
            let prevBearPushCnt = bearPushCnt
            if !inBullPb {
                if prevInBullPb { bullPushCnt = 0 }
                if confirmBull(i, minB: 40.0) { bullPushCnt += 1 }
            }
            if !inBearPb {
                if prevInBearPb { bearPushCnt = 0 }
                if confirmBear(i, minB: 40.0) { bearPushCnt += 1 }
            }
            bull3Warn = (bullPushCnt >= 3 && prevBullPushCnt < 3) ? 5 : max(0, bull3Warn - 1)
            bear3Warn = (bearPushCnt >= 3 && prevBearPushCnt < 3) ? 5 : max(0, bear3Warn - 1)

            let bearDiv = lastPriceHi.isFinite && lastMacdHi.isFinite && high[i] > lastPriceHi && macdGlobal[i] < lastMacdHi
            let bullDiv = lastPriceLo.isFinite && lastMacdLo.isFinite && low[i] < lastPriceLo && macdGlobal[i] > lastMacdLo

            let htfBull = !spaHtfEma[i].isFinite || close[i] > spaHtfEma[i]
            let htfBear = !spaHtfEma[i].isFinite || close[i] < spaHtfEma[i]

            let bullRetraceOk = bullPushTop.isFinite && bullPbLow.isFinite && sl1.isFinite && ((bullPushTop - bullPbLow) / max(bullPushTop - sl1, 0.0001) * 100.0 <= 40.0)
            let bearRetraceOk = bearPushBot.isFinite && bearPbHigh.isFinite && sh1.isFinite && ((bearPbHigh - bearPushBot) / max(sh1 - bearPushBot, 0.0001) * 100.0 <= 40.0)

            perfectLong[i] =
                mktState == 1 && bullStruct && bull3Warn == 0 &&
                prevInBullPb && !inBullPb && bullPbBars <= 4 && bullRetraceOk &&
                confirmBull(i, minB: 50.0) && macdGlobal[i] > 0 && htfBull && !bearDiv

            perfectShort[i] =
                mktState == -1 && bearStruct && bear3Warn == 0 &&
                prevInBearPb && !inBearPb && bearPbBars <= 4 && bearRetraceOk &&
                confirmBear(i, minB: 50.0) && macdGlobal[i] < 0 && htfBear && !bullDiv
        }
        return (perfectLong, perfectShort)
    }

    // MARK: - DT Trading System + S/R Lines + Real Dan Ta

    private struct DTResult {
        let longSignal: [Bool]
        let shortSignal: [Bool]
        let longFinal: [Bool]
        let shortFinal: [Bool]
        let longConfirm: [Bool]
        let shortConfirm: [Bool]
        let realLong: [Bool]
        let realShort: [Bool]
        let srLines: [OrderSignalV3SRLine]
    }

    private static func calcDTSystem(
        open: [Double], high: [Double], low: [Double], close: [Double], volume: [Double], timesSec: [Double],
        vwapNew: [Double], macdGlobal: [Double], signalGlobal: [Double],
        adxPlusBox: [Double], adxMinusBox: [Double], adxBox: [Double],
        longfilterSignal: [Bool], shortfilterSignal: [Bool],
        longTwoConsecutiveFiltered: [Bool], shortTwoConsecutiveFiltered: [Bool],
        bars30m: Int, showSR: Bool
    ) -> DTResult {
        let n = close.count
        let maFast = calcEMA(close, length: 20)
        let maMid = calcEMA(close, length: 60)
        let maSlow = calcEMA(close, length: 120)
        let vwap = calcSMA(vwapNew, length: 3)
        let rsi = calcRSI(close, length: 14)
        let volMa = calcSMA(volume, length: 20)

        let hiLag1 = [Double.nan] + Array(high.dropLast())
        let loLag1 = [Double.nan] + Array(low.dropLast())
        let macdLag1 = [Double.nan] + Array(macdGlobal.dropLast())
        let hh5 = calcHighest(hiLag1, length: 5)
        let ll5 = calcLowest(loLag1, length: 5)
        let macdHh5 = calcHighest(macdLag1, length: 5)
        let macdLl5 = calcLowest(macdLag1, length: 5)

        let pivHi = calcPivotHigh(high, left: 5, right: 5)
        let pivLo = calcPivotLow(low, left: 5, right: 5)

        var longSig = [Bool](repeating: false, count: n)
        var shortSig = [Bool](repeating: false, count: n)
        var longFinal = [Bool](repeating: false, count: n)
        var shortFinal = [Bool](repeating: false, count: n)

        var lastPh = Double.nan, prevPh = Double.nan, lastPl = Double.nan, prevPl = Double.nan
        var longLastBar = 0, shortLastBar = 0

        for i in 0..<n {
            if pivHi[i].isFinite { prevPh = lastPh; lastPh = pivHi[i] }
            if pivLo[i].isFinite { prevPl = lastPl; lastPl = pivLo[i] }

            let hh = lastPh.isFinite && prevPh.isFinite && lastPh > prevPh
            let hl = lastPl.isFinite && prevPl.isFinite && lastPl > prevPl
            let lh = lastPh.isFinite && prevPh.isFinite && lastPh < prevPh
            let ll = lastPl.isFinite && prevPl.isFinite && lastPl < prevPl

            let body = abs(close[i] - open[i])
            let fullRng = high[i] - low[i]
            let upSh = high[i] - max(close[i], open[i])
            let loSh = min(close[i], open[i]) - low[i]
            let isBull = close[i] > open[i]
            let isBear = close[i] < open[i]
            let doji = fullRng > 0 && body / fullRng < 0.1
            let hammer = loSh >= body * 2.0 && upSh < body * 0.3 && body > 0
            let invHammer = upSh >= body * 2.0 && loSh < body * 0.3 && body > 0
            let bullEngulf = i > 0 && isBull && close[i] > open[i - 1] && open[i] < close[i - 1] && !doji
            let bearEngulf = i > 0 && isBear && close[i] < open[i - 1] && open[i] > close[i - 1] && !doji
            let piercing = i > 0 && isBull && close[i - 1] < open[i - 1] && open[i] < close[i - 1] && close[i] > (open[i - 1] + close[i - 1]) * 0.5 && close[i] < open[i - 1]
            let darkCloud = i > 0 && isBear && close[i - 1] > open[i - 1] && open[i] > high[i - 1] && close[i] < (open[i - 1] + close[i - 1]) * 0.5 && close[i] > close[i - 1]

            let bullKline = (hammer && isBull) || bullEngulf || piercing
            let bearKline = (invHammer && isBear) || bearEngulf || darkCloud

            let bullDiv = low[i] < ll5[i] && !(macdGlobal[i] < macdLl5[i])
            let bearDiv = high[i] > hh5[i] && !(macdGlobal[i] > macdHh5[i])

            let isHighVol = volMa[i].isFinite && volume[i] > volMa[i] * 1.5
            let isLowVol = volMa[i].isFinite && volume[i] < volMa[i] * 0.7
            let volPriceUp = isHighVol && isBull
            let volPriceDn = isHighVol && isBear
            let maMidUp = i > 0 && maMid[i] > maMid[i - 1]

            let lCore = close[i] > vwap[i] && maFast[i] > maMid[i] && maMid[i] > maSlow[i] && macdGlobal[i] > signalGlobal[i] && rsi[i] > 50.0 && rsi[i] < 70.0
            let sCore = close[i] < vwap[i] && maFast[i] < maMid[i] && maMid[i] < maSlow[i] && macdGlobal[i] < signalGlobal[i] && rsi[i] < 50.0 && rsi[i] > 30.0

            let lStruct = (hh && hl) || (hh && maMidUp)
            let sStruct = (lh && ll) || (ll && !maMidUp)
            let lVol = volPriceUp || (isLowVol && isBull)
            let sVol = volPriceDn || (isLowVol && isBear)

            let lRaw = lCore && (bullKline || bullDiv) && lStruct && lVol
            let sRaw = sCore && (bearKline || bearDiv) && sStruct && sVol
            let lPerf = lCore && bullKline && lStruct && volPriceUp && !(rsi[i] > 70.0)
            let sPerf = sCore && bearKline && sStruct && volPriceDn && !(rsi[i] < 30.0)

            let lCool = (i - longLastBar) >= 5
            let sCool = (i - shortLastBar) >= 5
            let lS = lRaw && lCool
            let sS = sRaw && sCool
            if lS { longLastBar = i }
            if sS { shortLastBar = i }

            longSig[i] = lS
            shortSig[i] = sS
            longFinal[i] = (lS && longfilterSignal[i]) || (lPerf && longfilterSignal[i])
            shortFinal[i] = (sS && shortfilterSignal[i]) || (sPerf && shortfilterSignal[i])
        }

        // 30m confirmation (>=2 times)
        let lCnt30 = calcRollingSum(longFinal.map { $0 ? 1.0 : 0.0 }, length: bars30m)
        let sCnt30 = calcRollingSum(shortFinal.map { $0 ? 1.0 : 0.0 }, length: bars30m)
        let longConfirm = (0..<n).map { longFinal[$0] && lCnt30[$0].isFinite && lCnt30[$0] >= 2.0 }
        let shortConfirm = (0..<n).map { shortFinal[$0] && sCnt30[$0].isFinite && sCnt30[$0] >= 2.0 }

        // Real Dan Ta (35 min window, >= 5 highlight signals, <= 2% move)
        let winSec = 35.0 * 60.0
        var rdtLPrice = Double.nan, rdtLTime = Double.nan
        var rdtLCnt = 0, rdtLFired = false
        var rdtSPrice = Double.nan, rdtSTime = Double.nan
        var rdtSCnt = 0, rdtSFired = false
        var realLong = [Bool](repeating: false, count: n)
        var realShort = [Bool](repeating: false, count: n)

        for i in 0..<n {
            let t = timesSec[i]
            if longConfirm[i] { rdtLPrice = close[i]; rdtLTime = t; rdtLCnt = 0; rdtLFired = false }
            if shortConfirm[i] { rdtSPrice = close[i]; rdtSTime = t; rdtSCnt = 0; rdtSFired = false }

            let lIn = rdtLTime.isFinite && (t - rdtLTime) <= winSec
            let sIn = rdtSTime.isFinite && (t - rdtSTime) <= winSec

            if lIn && longTwoConsecutiveFiltered[i] { rdtLCnt += 1 }
            if sIn && shortTwoConsecutiveFiltered[i] { rdtSCnt += 1 }

            if !lIn && rdtLTime.isFinite { rdtLTime = .nan; rdtLPrice = .nan; rdtLCnt = 0; rdtLFired = false }
            if !sIn && rdtSTime.isFinite { rdtSTime = .nan; rdtSPrice = .nan; rdtSCnt = 0; rdtSFired = false }

            let lOk = rdtLPrice.isFinite && close[i] <= rdtLPrice * 1.02
            let sOk = rdtSPrice.isFinite && close[i] >= rdtSPrice * 0.98
            let rL = lIn && rdtLCnt >= 5 && lOk && !rdtLFired
            let rS = sIn && rdtSCnt >= 5 && sOk && !rdtSFired
            if rL { rdtLFired = true }
            if rS { rdtSFired = true }
            realLong[i] = rL
            realShort[i] = rS
        }

        // M12 S/R dashed lines (pivot 20/20)
        var srLines: [OrderSignalV3SRLine] = []
        if showSR {
            let srHi = calcPivotHigh(high, left: 20, right: 20)
            let srLo = calcPivotLow(low, left: 20, right: 20)
            for i in 20..<n {
                if srHi[i].isFinite {
                    srLines.append(OrderSignalV3SRLine(
                        id: "srh_\(i)", startTime: timesSec[i - 20], endTime: timesSec[i],
                        price: srHi[i], isResistance: true
                    ))
                }
                if srLo[i].isFinite {
                    srLines.append(OrderSignalV3SRLine(
                        id: "srl_\(i)", startTime: timesSec[i - 20], endTime: timesSec[i],
                        price: srLo[i], isResistance: false
                    ))
                }
            }
        }

        return DTResult(
            longSignal: longSig, shortSignal: shortSig,
            longFinal: longFinal, shortFinal: shortFinal,
            longConfirm: longConfirm, shortConfirm: shortConfirm,
            realLong: realLong, realShort: realShort,
            srLines: srLines
        )
    }

    // MARK: - 18-Line Multi-Period VWAP + Aggregated Signals (🔥聚多 / 🔥聚空)

    private static func calcAggregatedVWAPLabels(
        high: [Double], low: [Double], close: [Double], hl2: [Double], volume: [Double],
        timesSec: [Double], atr14: [Double],
        longSignalFilter: [Bool], shortSignalFilter: [Bool],
        noShort24h5m: [Bool], noLong24h5m: [Bool],
        bars10min: Int, vwapMult: Double
    ) -> [OrderSignalV3AggLabel] {
        let n = close.count
        var utcCal = Calendar(identifier: .gregorian)
        utcCal.timeZone = TimeZone(secondsFromGMT: 0)!
        utcCal.firstWeekday = 2 // Monday

        func periodBand(keyFn: (Double) -> Int) -> (vah: [Double], poc: [Double], val: [Double], pvah: [Double], ppoc: [Double], pval: [Double]) {
            var vah = [Double](repeating: .nan, count: n)
            var poc = [Double](repeating: .nan, count: n)
            var val = [Double](repeating: .nan, count: n)
            var pvah = [Double](repeating: .nan, count: n)
            var ppoc = [Double](repeating: .nan, count: n)
            var pval = [Double](repeating: .nan, count: n)
            var sPV = 0.0, sV = 0.0, sPV2 = 0.0
            var lastKey = Int.min
            var curPVah = Double.nan, curPPoc = Double.nan, curPVal = Double.nan

            for i in 0..<n {
                let k = keyFn(timesSec[i])
                let chg = (i > 0 && k != lastKey)
                if chg {
                    curPVah = vah[i - 1]; curPPoc = poc[i - 1]; curPVal = val[i - 1]
                    sPV = hl2[i] * volume[i]
                    sV = volume[i]
                    sPV2 = hl2[i] * hl2[i] * volume[i]
                } else {
                    sPV += hl2[i] * volume[i]
                    sV += volume[i]
                    sPV2 += hl2[i] * hl2[i] * volume[i]
                }
                lastKey = k
                if sV > 0 {
                    let v = sPV / sV
                    let sig = sqrt(max(sPV2 / sV - v * v, 0.0))
                    vah[i] = v + vwapMult * sig
                    poc[i] = v
                    val[i] = v - vwapMult * sig
                }
                pvah[i] = curPVah; ppoc[i] = curPPoc; pval[i] = curPVal
            }
            return (vah, poc, val, pvah, ppoc, pval)
        }

        let dB = periodBand { Int(floor($0 / 86_400.0)) }
        let wB = periodBand { t in
            let dt = Date(timeIntervalSince1970: t)
            let c = utcCal.dateComponents([.yearForWeekOfYear, .weekOfYear], from: dt)
            return (c.yearForWeekOfYear ?? 0) * 100 + (c.weekOfYear ?? 0)
        }
        let mB = periodBand { t in
            let dt = Date(timeIntervalSince1970: t)
            let c = utcCal.dateComponents([.year, .month], from: dt)
            return (c.year ?? 0) * 100 + (c.month ?? 0)
        }

        var aggLongRaw = [Bool](repeating: false, count: n)
        var aggShortRaw = [Bool](repeating: false, count: n)
        for i in 5..<n {
            let l5 = longSignalFilter[i] && longSignalFilter[i - 1] && longSignalFilter[i - 2] && longSignalFilter[i - 3] && longSignalFilter[i - 4]
            let s5 = shortSignalFilter[i] && shortSignalFilter[i - 1] && shortSignalFilter[i - 2] && shortSignalFilter[i - 3] && shortSignalFilter[i - 4]
            aggLongRaw[i] = l5 && !longSignalFilter[i - 5] && noShort24h5m[i]
            aggShortRaw[i] = s5 && !shortSignalFilter[i - 5] && noLong24h5m[i]
        }

        let sinceAggL = calcBarsSince(aggLongRaw)
        let sinceAggS = calcBarsSince(aggShortRaw)
        var aggLFired = false, aggSFired = false
        var labels: [OrderSignalV3AggLabel] = []

        for i in 0..<n {
            if aggLongRaw[i] { aggLFired = false }
            if aggShortRaw[i] { aggSFired = false }
            let lConf = longSignalFilter[i] && sinceAggL[i] >= 1 && sinceAggL[i] <= bars10min && !aggLFired
            let sConf = shortSignalFilter[i] && sinceAggS[i] >= 1 && sinceAggS[i] <= bars10min && !aggSFired
            if lConf { aggLFired = true }
            if sConf { aggSFired = true }
            guard lConf || sConf else { continue }

            let all18: [Double] = [
                dB.vah[i], dB.poc[i], dB.val[i], dB.pvah[i], dB.ppoc[i], dB.pval[i],
                wB.vah[i], wB.poc[i], wB.val[i], wB.pvah[i], wB.ppoc[i], wB.pval[i],
                mB.vah[i], mB.poc[i], mB.val[i], mB.pvah[i], mB.ppoc[i], mB.pval[i],
            ]
            // _no_vwap_cross: candle [low, high] must not contain any of the 18 lines
            var crossed = false
            for v in all18 where v.isFinite {
                if v >= low[i] && v <= high[i] { crossed = true; break }
            }
            if crossed { continue }

            // Exclude dvah/dpoc/dval for nearest R1 / S1
            var r1 = Double.nan, s1 = Double.nan
            for idx in 3..<18 {
                let v = all18[idx]
                guard v.isFinite else { continue }
                if v > close[i] {
                    if !r1.isFinite || v < r1 { r1 = v }
                } else if v < close[i] {
                    if !s1.isFinite || v > s1 { s1 = v }
                }
            }
            let r1Pct = r1.isFinite && close[i] > 0 ? (r1 / close[i] - 1.0) * 100.0 : Double.nan
            let s1Pct = s1.isFinite && s1 > 0 ? (close[i] / s1 - 1.0) * 100.0 : Double.nan
            let atr = atr14[i].isFinite ? atr14[i] : (high[i] - low[i])

            if lConf {
                let score = all18.reduce(0) { $0 + ($1.isFinite && close[i] > $1 ? 1 : 0) }
                let rr = (r1Pct.isFinite && s1Pct.isFinite && s1Pct > 0) ? (r1Pct / s1Pct) : Double.nan
                let perf = rr.isFinite && rr >= 3.0
                let header = perf ? "🔥聚多  \(score)/18  ⭐完美信号" : "🔥聚多  \(score)/18"
                let rrStr = rr.isFinite ? String(format: "RR: %.2f", rr) : "RR: -"
                labels.append(OrderSignalV3AggLabel(
                    id: "agg_l_\(i)", barIndex: i, time: timesSec[i],
                    price: low[i] - atr * 2.5, isBullish: true,
                    header: header, rrText: rrStr,
                    colorHex: perf ? 0xEAB308 : 0x22C55E
                ))
            }
            if sConf {
                let score = all18.reduce(0) { $0 + ($1.isFinite && close[i] < $1 ? 1 : 0) }
                let rr = (s1Pct.isFinite && r1Pct.isFinite && r1Pct > 0) ? (s1Pct / r1Pct) : Double.nan
                let perf = rr.isFinite && rr >= 3.0
                let header = perf ? "🔥聚空  \(score)/18  ⭐完美信号" : "🔥聚空  \(score)/18"
                let rrStr = rr.isFinite ? String(format: "RR: %.2f", rr) : "RR: -"
                labels.append(OrderSignalV3AggLabel(
                    id: "agg_s_\(i)", barIndex: i, time: timesSec[i],
                    price: high[i] + atr * 2.5, isBullish: false,
                    header: header, rrText: rrStr,
                    colorHex: perf ? 0xEAB308 : 0xEC4899
                ))
            }
        }
        return labels
    }

    // MARK: - TA & Math Kernels (Pine v6 Semantics)

    private static func calcDailyVWAP(hlc3: [Double], volume: [Double], timesSec: [Double]) -> [Double] {
        let n = hlc3.count
        var out = [Double](repeating: .nan, count: n)
        var cumV = 0.0, cumPV = 0.0, lastDay = Int.min
        for i in 0..<n {
            let day = Int(floor(timesSec[i] / 86_400.0))
            if day != lastDay { cumV = 0; cumPV = 0; lastDay = day }
            cumV += volume[i]
            cumPV += volume[i] * hlc3[i]
            out[i] = cumV > 0 ? cumPV / cumV : Double.nan
        }
        return out
    }

    private static func calcSTCFilter(close: [Double], length: Int, fastLen: Int, slowLen: Int) -> ([Bool], [Bool]) {
        let n = close.count
        let fast = calcEMA(close, length: fastLen)
        let slow = calcEMA(close, length: slowLen)
        let macd = (0..<n).map { fast[$0] - slow[$0] }
        let lo1 = calcLowest(macd, length: length)
        let hi1 = calcHighest(macd, length: length)
        var ccccc = [Double](repeating: 0, count: n)
        var ddd = [Double](repeating: 0, count: n)
        for i in 0..<n {
            let span = hi1[i] - lo1[i]
            if span.isFinite && span > 0 && macd[i].isFinite {
                ccccc[i] = (macd[i] - lo1[i]) / span * 100.0
            } else {
                ccccc[i] = i > 0 ? ccccc[i - 1] : 0.0
            }
            ddd[i] = i == 0 ? ccccc[i] : ddd[i - 1] + 0.5 * (ccccc[i] - ddd[i - 1])
        }
        let lo2 = calcLowest(ddd, length: length)
        let hi2 = calcHighest(ddd, length: length)
        var dddddd = [Double](repeating: 0, count: n)
        var eeeee = [Double](repeating: 0, count: n)
        for i in 0..<n {
            let span = hi2[i] - lo2[i]
            if span.isFinite && span > 0 {
                dddddd[i] = (ddd[i] - lo2[i]) / span * 100.0
            } else {
                dddddd[i] = i > 0 ? dddddd[i - 1] : 0.0
            }
            eeeee[i] = i == 0 ? dddddd[i] : eeeee[i - 1] + 0.5 * (dddddd[i] - eeeee[i - 1])
        }
        var isGreen = [Bool](repeating: false, count: n)
        for i in 1..<n { isGreen[i] = eeeee[i] > eeeee[i - 1] }
        var fl = [Bool](repeating: false, count: n)
        var fs = [Bool](repeating: false, count: n)
        for i in 1..<n {
            fl[i] = isGreen[i] && isGreen[i - 1]
            fs[i] = !isGreen[i] && !isGreen[i - 1]
        }
        return (fl, fs)
    }

    private static func calcQQE(high: [Double], low: [Double], len: Int, mtf: Int, smooth: Int, mult: Double) -> ([Bool], [Bool]) {
        let n = low.count
        let wilders = len * 2 - 1

        func mtfRsi(_ src: [Double]) -> [Double] {
            var up = [Double](repeating: .nan, count: n)
            var dn = [Double](repeating: .nan, count: n)
            for i in mtf..<n {
                let chg = src[i] - src[i - mtf]
                up[i] = max(chg, 0)
                dn[i] = -min(chg, 0)
            }
            let rU = calcRMA(up, length: len * mtf)
            let rD = calcRMA(dn, length: len * mtf)
            return (0..<n).map { i in
                guard rU[i].isFinite && rD[i].isFinite else { return .nan }
                if rD[i] == 0 { return 100.0 }
                if rU[i] == 0 { return 0.0 }
                return 100.0 - 100.0 / (1.0 + rU[i] / rD[i])
            }
        }

        let upEma = calcEMA(mtfRsi(low), length: smooth)
        let upAtr = (0..<n).map { i in (i > 0 && upEma[i].isFinite && upEma[i - 1].isFinite) ? abs(upEma[i - 1] - upEma[i]) : Double.nan }
        let upDiff = calcEMA(calcEMA(upAtr, length: wilders), length: wilders).map { $0 * mult }

        let dnEma = calcEMA(mtfRsi(high), length: smooth)
        let dnAtr = (0..<n).map { i in (i > 0 && dnEma[i].isFinite && dnEma[i - 1].isFinite) ? abs(dnEma[i - 1] - dnEma[i]) : Double.nan }
        let dnDiff = calcEMA(calcEMA(dnAtr, length: wilders), length: wilders).map { $0 * mult }

        var upBand = [Double](repeating: 0, count: n)
        var dnBand = [Double](repeating: 0, count: n)
        var qqeUp = [Bool](repeating: false, count: n)
        var qqeDn = [Bool](repeating: false, count: n)

        for i in 0..<n {
            let uMa = (upEma[i].isFinite && upDiff[i].isFinite) ? (upEma[i] - upDiff[i]) : 0.0
            let dMa = (dnEma[i].isFinite && dnDiff[i].isFinite) ? (dnEma[i] + dnDiff[i]) : 0.0
            if i > 0 {
                upBand[i] = (upEma[i - 1] > upBand[i - 1] && upEma[i] > upBand[i - 1]) ? max(uMa, upBand[i - 1]) : uMa
                dnBand[i] = (dnEma[i - 1] < dnBand[i - 1] && dnEma[i] < dnBand[i - 1]) ? min(dMa, dnBand[i - 1]) : dMa
            } else {
                upBand[i] = uMa; dnBand[i] = dMa
            }
            if i >= 2 {
                qqeUp[i] = dnEma[i] > dnBand[i - 1] && dnEma[i - 1] <= dnBand[i - 2]
                qqeDn[i] = upEma[i] < upBand[i - 1] && upEma[i - 1] >= upBand[i - 2]
            }
        }
        return (qqeUp, qqeDn)
    }

    private static func calcSSL(high: [Double], low: [Double], close: [Double], length: Int) -> [Double] {
        let n = close.count
        let hh = calcHMA(high, length: length)
        let ll = calcHMA(low, length: length)
        var out = [Double](repeating: .nan, count: n)
        var hlv = 0
        for i in 0..<n {
            if hh[i].isFinite && close[i] > hh[i] { hlv = 1 }
            else if ll[i].isFinite && close[i] < ll[i] { hlv = -1 }
            out[i] = hlv < 0 ? hh[i] : ll[i]
        }
        return out
    }

    private static func calcCOVWMA(_ src: [Double], length: Int) -> [Double] {
        let n = src.count
        let sd = calcStdev(src, length: length)
        let sm = calcSMA(src, length: length)
        let cov = (0..<n).map { (sd[$0].isFinite && sm[$0].isFinite && sm[$0] != 0) ? sd[$0] / sm[$0] : Double.nan }
        let cw = (0..<n).map { (cov[$0].isFinite && src[$0].isFinite) ? src[$0] * cov[$0] : Double.nan }
        let sumCw = calcRollingSum(cw, length: length)
        let sumCov = calcRollingSum(cov, length: length)
        return (0..<n).map { (sumCw[$0].isFinite && sumCov[$0].isFinite && sumCov[$0] != 0) ? sumCw[$0] / sumCov[$0] : Double.nan }
    }

    private static func calcRangeFilterCore(_ src: [Double], per: Int, mult: Double) -> ([Double], [Double], [Double], [Double]) {
        let n = src.count
        let wper = per * 2 - 1
        let absDiff = (0..<n).map { i in i > 0 ? abs(src[i] - src[i - 1]) : Double.nan }
        let smrng = calcEMA(calcEMA(absDiff, length: per), length: wper).map { $0 * mult }
        var filt = [Double](repeating: 0, count: n)
        var upw = [Double](repeating: 0, count: n)
        var dnw = [Double](repeating: 0, count: n)
        for i in 0..<n {
            let prev = i > 0 ? filt[i - 1] : 0.0
            let r = smrng[i].isFinite ? smrng[i] : 0.0
            if src[i] > prev {
                filt[i] = (src[i] - r) < prev ? prev : (src[i] - r)
            } else {
                filt[i] = (src[i] + r) > prev ? prev : (src[i] + r)
            }
            if i > 0 {
                upw[i] = filt[i] > filt[i - 1] ? upw[i - 1] + 1 : (filt[i] < filt[i - 1] ? 0 : upw[i - 1])
                dnw[i] = filt[i] < filt[i - 1] ? dnw[i - 1] + 1 : (filt[i] > filt[i - 1] ? 0 : dnw[i - 1])
            }
        }
        return (smrng, filt, upw, dnw)
    }

    private static func calcSelfPoweredKAMA(close: [Double], length: Int) -> [Double] {
        let n = close.count
        let absChg1 = (0..<n).map { i in i > 0 ? abs(close[i] - close[i - 1]) : 0.0 }
        let sumChg = calcRollingSum(absChg1, length: length)
        var out = [Double](repeating: .nan, count: n)
        for i in 0..<n {
            let prev = (i > 0 && out[i - 1].isFinite) ? out[i - 1] : close[i]
            if i >= length, sumChg[i].isFinite, sumChg[i] > 0 {
                let er = abs(close[i] - close[i - length]) / sumChg[i]
                let per = er > 1e-9 ? Foundation.pow(er, 1.0 / er) : 0.0
                let clampedPer = per.isFinite ? min(1.0, max(0.0, per)) : 0.0
                out[i] = clampedPer * close[i] + (1.0 - clampedPer) * prev
            } else {
                out[i] = prev
            }
        }
        return out
    }

    private static func calcT3(_ src: [Double], length: Int, a1: Double) -> [Double] {
        let e1 = calcEMA(src, length: length)
        let e2 = calcEMA(e1, length: length)
        let e3 = calcEMA(e2, length: length)
        let e4 = calcEMA(e3, length: length)
        let e5 = calcEMA(e4, length: length)
        let e6 = calcEMA(e5, length: length)
        let a2 = a1 * a1, a3 = a2 * a1
        let c1 = -a3
        let c2 = 3.0 * a2 + 3.0 * a3
        let c3 = -6.0 * a2 - 3.0 * a1 - 3.0 * a3
        let c4 = 1.0 + 3.0 * a1 + a3 + 3.0 * a2
        return (0..<src.count).map { c1 * e6[$0] + c2 * e5[$0] + c3 * e4[$0] + c4 * e3[$0] }
    }

    static func calcSAR(high: [Double], low: [Double], start: Double, inc: Double, maxVal: Double) -> [Double] {
        let n = high.count
        guard n >= 2 else { return [Double](repeating: .nan, count: n) }
        var out = [Double](repeating: .nan, count: n)
        var isLong = high[1] >= high[0]
        var af = start
        var ep = isLong ? high[1] : low[1]
        var sar = isLong ? low[0] : high[0]
        out[1] = sar

        for i in 2..<n {
            sar = sar + af * (ep - sar)
            if isLong {
                sar = min(sar, low[i - 1], low[i - 2])
                if low[i] < sar {
                    isLong = false
                    sar = ep
                    ep = low[i]
                    af = start
                } else if high[i] > ep {
                    ep = high[i]
                    af = min(maxVal, af + inc)
                }
            } else {
                sar = max(sar, high[i - 1], high[i - 2])
                if high[i] > sar {
                    isLong = true
                    sar = ep
                    ep = high[i]
                    af = start
                } else if low[i] < ep {
                    ep = low[i]
                    af = min(maxVal, af + inc)
                }
            }
            out[i] = sar
        }
        return out
    }

    private static func calcDMI(high: [Double], low: [Double], close: [Double], diLen: Int, adxSmooth: Int) -> ([Double], [Double], [Double]) {
        let n = high.count
        var pdm = [Double](repeating: .nan, count: n)
        var mdm = [Double](repeating: .nan, count: n)
        for i in 1..<n {
            let up = high[i] - high[i - 1]
            let dn = low[i - 1] - low[i]
            pdm[i] = (up > dn && up > 0) ? up : 0.0
            mdm[i] = (dn > up && dn > 0) ? dn : 0.0
        }
        let trRma = calcRMA(calcTR(high: high, low: low, close: close), length: diLen)
        let pRma = calcRMA(pdm, length: diLen)
        let mRma = calcRMA(mdm, length: diLen)
        var plus = [Double](repeating: .nan, count: n)
        var minus = [Double](repeating: .nan, count: n)
        var dx = [Double](repeating: .nan, count: n)
        for i in 0..<n {
            guard trRma[i].isFinite, trRma[i] > 0, pRma[i].isFinite, mRma[i].isFinite else { continue }
            let p = 100.0 * pRma[i] / trRma[i]
            let m = 100.0 * mRma[i] / trRma[i]
            plus[i] = p; minus[i] = m
            let sum = p + m
            dx[i] = sum == 0 ? 0.0 : 100.0 * abs(p - m) / sum
        }
        let adx = calcRMA(dx, length: adxSmooth)
        return (plus, minus, adx)
    }

    private static func calcADXWilder(high: [Double], low: [Double], close: [Double], length: Int) -> ([Double], [Double], [Double]) {
        calcDMI(high: high, low: low, close: close, diLen: length, adxSmooth: length)
    }

    private static func calcADXMasanakamura(high: [Double], low: [Double], close: [Double], length: Int) -> ([Double], [Double], [Double]) {
        let n = high.count
        let lenD = Double(max(1, length))
        var sTr = 0.0, sP = 0.0, sM = 0.0
        var dip = [Double](repeating: .nan, count: n)
        var dim = [Double](repeating: .nan, count: n)
        var dx = [Double](repeating: .nan, count: n)
        for i in 0..<n {
            let pc = i > 0 ? close[i - 1] : 0.0
            let ph = i > 0 ? high[i - 1] : 0.0
            let pl = i > 0 ? low[i - 1] : 0.0
            let tr = max(high[i] - low[i], max(abs(high[i] - pc), abs(low[i] - pc)))
            let dmP = (high[i] - ph > pl - low[i]) ? max(high[i] - ph, 0) : 0
            let dmM = (pl - low[i] > high[i] - ph) ? max(pl - low[i], 0) : 0
            sTr = sTr - (sTr / lenD) + tr
            sP = sP - (sP / lenD) + dmP
            sM = sM - (sM / lenD) + dmM
            if sTr > 0 {
                let p = sP / sTr * 100.0
                let m = sM / sTr * 100.0
                dip[i] = p; dim[i] = m
                dx[i] = (p + m) > 0 ? abs(p - m) / (p + m) * 100.0 : 0.0
            }
        }
        return (dip, dim, calcSMA(dx, length: length))
    }

    private static func calcMACD(_ src: [Double], fast: Int, slow: Int, signal: Int) -> ([Double], [Double], [Double]) {
        let f = calcEMA(src, length: fast)
        let s = calcEMA(src, length: slow)
        let m = (0..<src.count).map { f[$0] - s[$0] }
        let sig = calcEMA(m, length: signal)
        let h = (0..<src.count).map { m[$0] - sig[$0] }
        return (m, sig, h)
    }

    private static func calcSMA(_ src: [Double], length: Int) -> [Double] {
        let n = src.count
        var out = [Double](repeating: .nan, count: n)
        guard length > 0, length <= n else { return out }
        var sum = 0.0, valid = 0
        for i in 0..<n {
            if src[i].isFinite { sum += src[i]; valid += 1 }
            if i >= length, src[i - length].isFinite { sum -= src[i - length]; valid -= 1 }
            if i >= length - 1 && valid == length { out[i] = sum / Double(length) }
        }
        return out
    }

    private static func calcEMA(_ src: [Double], length: Int) -> [Double] {
        let n = src.count
        var out = [Double](repeating: .nan, count: n)
        guard length > 0 else { return out }
        let alpha = 2.0 / Double(length + 1)
        var ema = Double.nan, seedSum = 0.0, seedCnt = 0
        for i in 0..<n {
            let v = src[i]
            guard v.isFinite else { continue }
            if !ema.isFinite {
                seedSum += v; seedCnt += 1
                if seedCnt == length { ema = seedSum / Double(length); out[i] = ema }
            } else {
                ema = alpha * v + (1.0 - alpha) * ema
                out[i] = ema
            }
        }
        return out
    }

    private static func calcEMA(haUOrHigh src: [Double], length: Int) -> [Double] {
        calcEMA(src, length: length)
    }

    private static func calcRMA(_ src: [Double], length: Int) -> [Double] {
        let n = src.count
        var out = [Double](repeating: .nan, count: n)
        guard length > 0 else { return out }
        let alpha = 1.0 / Double(length)
        var rma = Double.nan, seedSum = 0.0, seedCnt = 0
        for i in 0..<n {
            let v = src[i]
            guard v.isFinite else { continue }
            if !rma.isFinite {
                seedSum += v; seedCnt += 1
                if seedCnt == length { rma = seedSum / Double(length); out[i] = rma }
            } else {
                rma = alpha * v + (1.0 - alpha) * rma
                out[i] = rma
            }
        }
        return out
    }

    private static func calcWMA(_ src: [Double], length: Int) -> [Double] {
        let n = src.count
        var out = [Double](repeating: .nan, count: n)
        guard length > 0, length <= n else { return out }
        let denom = Double(length * (length + 1)) * 0.5
        for i in (length - 1)..<n {
            var num = 0.0, ok = true
            for k in 0..<length {
                let v = src[i - length + 1 + k]
                if !v.isFinite { ok = false; break }
                num += v * Double(k + 1)
            }
            if ok { out[i] = num / denom }
        }
        return out
    }

    private static func calcHMA(_ src: [Double], length: Int) -> [Double] {
        let half = max(1, length / 2)
        let sq = max(1, Int(Foundation.round(sqrt(Double(max(1, length))))))
        let w1 = calcWMA(src, length: half)
        let w2 = calcWMA(src, length: max(1, length))
        let diff = (0..<src.count).map { 2.0 * w1[$0] - w2[$0] }
        return calcWMA(diff, length: sq)
    }

    private static func calcVWMA(_ src: [Double], volume: [Double], length: Int) -> [Double] {
        let pv = (0..<src.count).map { src[$0] * volume[$0] }
        let sPv = calcSMA(pv, length: length)
        let sV = calcSMA(volume, length: length)
        return (0..<src.count).map { (sPv[$0].isFinite && sV[$0].isFinite && sV[$0] > 0) ? sPv[$0] / sV[$0] : Double.nan }
    }

    private static func calcOBV(close: [Double], volume: [Double]) -> [Double] {
        let n = close.count
        var out = [Double](repeating: 0, count: n)
        for i in 1..<n {
            if close[i] > close[i - 1] { out[i] = out[i - 1] + volume[i] }
            else if close[i] < close[i - 1] { out[i] = out[i - 1] - volume[i] }
            else { out[i] = out[i - 1] }
        }
        return out
    }

    private static func calcTR(high: [Double], low: [Double], close: [Double]) -> [Double] {
        let n = high.count
        var out = [Double](repeating: .nan, count: n)
        for i in 0..<n {
            if i == 0 { out[i] = high[i] - low[i] }
            else {
                let pc = close[i - 1]
                out[i] = max(high[i] - low[i], max(abs(high[i] - pc), abs(low[i] - pc)))
            }
        }
        return out
    }

    private static func calcRSI(_ src: [Double], length: Int) -> [Double] {
        let n = src.count
        var gains = [Double](repeating: .nan, count: n)
        var losses = [Double](repeating: .nan, count: n)
        for i in 1..<n where src[i].isFinite && src[i - 1].isFinite {
            let d = src[i] - src[i - 1]
            gains[i] = max(0, d)
            losses[i] = max(0, -d)
        }
        let ag = calcRMA(gains, length: length)
        let al = calcRMA(losses, length: length)
        var out = [Double](repeating: .nan, count: n)
        for i in 0..<n where ag[i].isFinite && al[i].isFinite {
            out[i] = al[i] == 0 ? 100.0 : 100.0 - 100.0 / (1.0 + ag[i] / al[i])
        }
        return out
    }

    private static func calcVariance(_ src: [Double], length: Int) -> [Double] {
        let n = src.count
        var out = [Double](repeating: .nan, count: n)
        guard length > 0, length <= n else { return out }
        let mean = calcSMA(src, length: length)
        for i in (length - 1)..<n {
            let m = mean[i]
            guard m.isFinite else { continue }
            var sq = 0.0, ok = true
            for k in (i - length + 1)...i {
                if !src[k].isFinite { ok = false; break }
                let d = src[k] - m
                sq += d * d
            }
            if ok { out[i] = sq / Double(length) }
        }
        return out
    }

    private static func calcStdev(_ src: [Double], length: Int) -> [Double] {
        calcVariance(src, length: length).map { $0.isFinite ? sqrt($0) : .nan }
    }

    private static func calcRollingSum(_ src: [Double], length: Int) -> [Double] {
        let n = src.count
        var out = [Double](repeating: .nan, count: n)
        guard length > 0, length <= n else { return out }
        var sum = 0.0, valid = 0
        for i in 0..<n {
            if src[i].isFinite { sum += src[i]; valid += 1 }
            if i >= length, src[i - length].isFinite { sum -= src[i - length]; valid -= 1 }
            if i >= length - 1 && valid == length { out[i] = sum }
        }
        return out
    }

    private static func calcHighest(_ src: [Double], length: Int) -> [Double] {
        let n = src.count
        var out = [Double](repeating: .nan, count: n)
        guard length > 0, length <= n else { return out }
        for i in (length - 1)..<n {
            var best = -Double.infinity, ok = true
            for k in (i - length + 1)...i {
                if !src[k].isFinite { ok = false; break }
                if src[k] > best { best = src[k] }
            }
            if ok { out[i] = best }
        }
        return out
    }

    private static func calcLowest(_ src: [Double], length: Int) -> [Double] {
        let n = src.count
        var out = [Double](repeating: .nan, count: n)
        guard length > 0, length <= n else { return out }
        for i in (length - 1)..<n {
            var best = Double.infinity, ok = true
            for k in (i - length + 1)...i {
                if !src[k].isFinite { ok = false; break }
                if src[k] < best { best = src[k] }
            }
            if ok { out[i] = best }
        }
        return out
    }

    private static func calcChange(_ src: [Double], length: Int) -> [Double] {
        let n = src.count
        var out = [Double](repeating: .nan, count: n)
        guard length > 0, length < n else { return out }
        for i in length..<n { out[i] = src[i] - src[i - length] }
        return out
    }

    private static func calcCrossover(_ a: [Double], _ b: [Double]) -> [Bool] {
        let n = min(a.count, b.count)
        var out = [Bool](repeating: false, count: n)
        for i in 1..<n where a[i].isFinite && b[i].isFinite && a[i - 1].isFinite && b[i - 1].isFinite {
            out[i] = a[i] > b[i] && a[i - 1] <= b[i - 1]
        }
        return out
    }

    private static func calcCrossunder(_ a: [Double], _ b: [Double]) -> [Bool] {
        let n = min(a.count, b.count)
        var out = [Bool](repeating: false, count: n)
        for i in 1..<n where a[i].isFinite && b[i].isFinite && a[i - 1].isFinite && b[i - 1].isFinite {
            out[i] = a[i] < b[i] && a[i - 1] >= b[i - 1]
        }
        return out
    }

    private static func calcCross(_ a: [Double], _ b: [Double]) -> [Bool] {
        let n = min(a.count, b.count)
        var out = [Bool](repeating: false, count: n)
        for i in 1..<n where a[i].isFinite && b[i].isFinite && a[i - 1].isFinite && b[i - 1].isFinite {
            out[i] = (a[i] > b[i] && a[i - 1] <= b[i - 1]) || (a[i] < b[i] && a[i - 1] >= b[i - 1])
        }
        return out
    }

    /// Returns -1 when condition has never occurred (matching Pine `na`).
    private static func calcBarsSince(_ cond: [Bool]) -> [Int] {
        let n = cond.count
        var out = [Int](repeating: -1, count: n)
        var last = -1
        for i in 0..<n {
            if cond[i] { last = i }
            if last >= 0 { out[i] = i - last }
        }
        return out
    }

    private static func calcValueWhen(cond: [Bool], src: [Double], occurrence: Int) -> [Double] {
        let n = min(cond.count, src.count)
        var out = [Double](repeating: .nan, count: n)
        var history: [Double] = []
        for i in 0..<n {
            if cond[i] { history.append(src[i]) }
            if history.count > occurrence {
                out[i] = history[history.count - 1 - occurrence]
            }
        }
        return out
    }

    private static func calcPivotHigh(_ src: [Double], left: Int, right: Int) -> [Double] {
        let n = src.count
        var out = [Double](repeating: .nan, count: n)
        guard left + right < n else { return out }
        for i in (left + right)..<n {
            let c = i - right
            let cv = src[c]
            guard cv.isFinite else { continue }
            var ok = true
            for k in (c - left)..<c where src[k] > cv { ok = false; break }
            if ok {
                for k in (c + 1)...(c + right) where src[k] >= cv { ok = false; break }
            }
            if ok { out[i] = cv }
        }
        return out
    }

    private static func calcPivotLow(_ src: [Double], left: Int, right: Int) -> [Double] {
        let n = src.count
        var out = [Double](repeating: .nan, count: n)
        guard left + right < n else { return out }
        for i in (left + right)..<n {
            let c = i - right
            let cv = src[c]
            guard cv.isFinite else { continue }
            var ok = true
            for k in (c - left)..<c where src[k] < cv { ok = false; break }
            if ok {
                for k in (c + 1)...(c + right) where src[k] <= cv { ok = false; break }
            }
            if ok { out[i] = cv }
        }
        return out
    }

    /// Pine `dayofweek`: 1 = Sunday .. 7 = Saturday (UTC).
    private static func pineDayOfWeek(epochSeconds: Double) -> Int {
        // 1970-01-01 was Thursday (Pine dayofweek = 5)
        let days = Int(floor(epochSeconds / 86_400.0))
        let mod = ((days + 4) % 7 + 7) % 7 // 0=Sun..6=Sat
        return mod + 1
    }
}

import Foundation

// MARK: - 动能指标 1.0 (`source_momentum_v1.pine`, 1:1 Pine v6 port)

struct MomentumDiamondEvent: Equatable, Identifiable {
    let barIndex: Int
    let time: Double
    let price: Double
    let isUpper: Bool // true = red diamond (osc fell from +100), false = blue diamond (osc rose from -100)

    var id: String { "\(barIndex)-\(isUpper ? "U" : "L")" }
}

struct MomentumAlertTag: Equatable, Identifiable {
    let barIndex: Int
    let time: Double
    let price: Double
    let isUp: Bool // true = "动能↑" (black pill above high), false = "动能↓" (red pill below low)

    var id: String { "\(barIndex)-\(isUp ? "UP" : "DN")" }
}

struct MomentumV1Snapshot: Equatable {
    let fingerprint: String
    let times: [Double]
    let ma: [Double]
    let osc: [Double]
    /// Per-bar gradient color hex (`TColor` from -100..+100); nil when osc is NaN.
    let barColors: [UInt32?]
    /// Line-break upper resistance series (`upper[1] != upper ? na : upper`).
    let upperLevel: [Double]
    /// Line-break lower support series (`lower[1] != lower ? na : lower`).
    let lowerLevel: [Double]
    let diamonds: [MomentumDiamondEvent]
    let alertTags: [MomentumAlertTag]
    let latestOsc: Double?
    let latestColorHex: UInt32?
    let latestTime: Double?
    let latestClose: Double?

    static let empty = MomentumV1Snapshot(
        fingerprint: "",
        times: [],
        ma: [],
        osc: [],
        barColors: [],
        upperLevel: [],
        lowerLevel: [],
        diamonds: [],
        alertTags: [],
        latestOsc: nil,
        latestColorHex: nil,
        latestTime: nil,
        latestClose: nil
    )

    var isEmpty: Bool { times.isEmpty }
}

enum MomentumV1Engine {
    static func compute(
        candles: [Candle],
        period: CandlePeriod,
        settings: MomentumV1Settings = .default,
        cutoffTime: Double? = nil
    ) -> MomentumV1Snapshot {
        let filtered: [Candle] = {
            guard let cutoff = cutoffTime else { return candles }
            return candles.filter { $0.time < cutoff }
        }()
        let n = filtered.count
        guard let first = filtered.first, let last = filtered.last else { return .empty }
        let fp = "\(n)|\(period.rawValue)|\(first.time)|\(last.time)|\(last.close)|\(last.high)|\(last.low)|\(settings.fingerprint)"

        let closes = filtered.map(\.close)
        let volumes = filtered.map(\.volume)
        let len = max(1, min(500, settings.maLength))

        let maSeries: [Double] = {
            switch settings.maType {
            case .sma: return SpikeIndicatorMath.sma(closes, length: len)
            case .ema: return SpikeIndicatorMath.pineEMA(closes, length: len)
            case .rma: return SpikeIndicatorMath.smma(closes, length: len)
            case .wma: return SpikeIndicatorMath.wma(closes, length: len)
            case .vwma: return SpikeIndicatorMath.vwma(closes, volumes: volumes, length: len)
            }
        }()

        var diff = Array(repeating: Double.nan, count: n)
        var absDiff = Array(repeating: Double.nan, count: n)
        for i in 0..<n {
            if closes[i].isFinite && maSeries[i].isFinite {
                let d = closes[i] - maSeries[i]
                diff[i] = d
                absDiff[i] = abs(d)
            }
        }

        let maxVal = SpikeIndicatorMath.rollingHighest(absDiff, length: 50)
        var osc = Array(repeating: Double.nan, count: n)
        var barColors = Array<UInt32?>(repeating: nil, count: n)
        for i in 0..<n {
            if diff[i].isFinite && maxVal[i].isFinite && maxVal[i] > 1e-12 {
                let v = (diff[i] / maxVal[i]) * 100.0
                osc[i] = v
                barColors[i] = SpikeIndicatorMath.gradientHex(
                    value: v,
                    minVal: -100.0,
                    maxVal: 100.0,
                    lowHex: settings.colDnHex,
                    highHex: settings.colUpHex
                )
            }
        }

        let atr14 = SpikeIndicatorMath.atr(filtered, length: 14)

        // State machine for upper/lower S/R levels, diamond extreme turns & window alert tags
        var upper = Double.nan
        var lower = Double.nan
        var prevUpper = Double.nan
        var prevLower = Double.nan
        var startUp = 0
        var startDn = 0

        var upperPlot = Array(repeating: Double.nan, count: n)
        var lowerPlot = Array(repeating: Double.nan, count: n)
        var diamonds: [MomentumDiamondEvent] = []
        var alertTags: [MomentumAlertTag] = []

        var lastOscUpBar: Int? = nil
        var lastOscDnBar: Int? = nil
        let winBars = max(1, min(100, settings.alertOscBars))
        let reqCount = max(1, min(winBars, settings.alertOscCount))
        let thresh = settings.alertOscThreshold
        let minGap = max(1, settings.oscAlertMinBars)

        for i in 0..<n {
            prevUpper = upper
            prevLower = lower

            if i > 0, osc[i - 1].isFinite, osc[i].isFinite {
                // Exact Pine check: `osc[1] == 100 and osc < 100` (tolerate tiny IEEE754 epsilon)
                if abs(osc[i - 1] - 100.0) < 1e-9 && osc[i] < 100.0 - 1e-12 {
                    upper = filtered[i - 1].high
                    startUp = i
                    diamonds.append(MomentumDiamondEvent(
                        barIndex: i,
                        time: filtered[i].time,
                        price: filtered[i - 1].high,
                        isUpper: true
                    ))
                }
                if abs(osc[i - 1] + 100.0) < 1e-9 && osc[i] > -100.0 + 1e-12 {
                    startDn = i
                    lower = filtered[i - 1].low
                    diamonds.append(MomentumDiamondEvent(
                        barIndex: i,
                        time: filtered[i].time,
                        price: filtered[i - 1].low,
                        isUpper: false
                    ))
                }
            }

            if upper.isFinite && filtered[i].high > upper && (i - startUp) > 10 {
                upper = Double.nan
            }
            if lower.isFinite && filtered[i].low < lower && (i - startDn) > 10 {
                lower = Double.nan
            }

            // `plot(upper[1] != upper ? na : upper, style=linebr)`
            if upper.isFinite && prevUpper.isFinite && upper == prevUpper {
                upperPlot[i] = upper
            }
            if lower.isFinite && prevLower.isFinite && lower == prevLower {
                lowerPlot[i] = lower
            }

            if settings.useOscAlert && i >= winBars - 1 {
                var upCnt = 0
                var dnCnt = 0
                for k in 0..<winBars {
                    let v = osc[i - k]
                    if v.isFinite {
                        if v >= thresh { upCnt += 1 }
                        if v <= -thresh { dnCnt += 1 }
                    }
                }
                let offset = (atr14[i].isFinite ? atr14[i] : (filtered[i].high - filtered[i].low)) * 0.5
                if upCnt >= reqCount && (lastOscUpBar == nil || i - lastOscUpBar! > minGap) {
                    alertTags.append(MomentumAlertTag(
                        barIndex: i,
                        time: filtered[i].time,
                        price: filtered[i].high + offset,
                        isUp: true
                    ))
                    lastOscUpBar = i
                }
                if dnCnt >= reqCount && (lastOscDnBar == nil || i - lastOscDnBar! > minGap) {
                    alertTags.append(MomentumAlertTag(
                        barIndex: i,
                        time: filtered[i].time,
                        price: filtered[i].low - offset,
                        isUp: false
                    ))
                    lastOscDnBar = i
                }
            }
        }

        let lastOscVal = osc.last.flatMap { $0.isFinite ? $0 : nil }
        let lastCol = barColors.last ?? nil

        return MomentumV1Snapshot(
            fingerprint: fp,
            times: filtered.map(\.time),
            ma: maSeries,
            osc: osc,
            barColors: barColors,
            upperLevel: upperPlot,
            lowerLevel: lowerPlot,
            diamonds: diamonds,
            alertTags: alertTags,
            latestOsc: lastOscVal,
            latestColorHex: lastCol,
            latestTime: last.time,
            latestClose: last.close
        )
    }
}

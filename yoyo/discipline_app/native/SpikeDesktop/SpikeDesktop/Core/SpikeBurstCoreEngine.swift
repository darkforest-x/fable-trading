import Foundation
import CoreGraphics

// MARK: - Shared Rendering Primitives for SPIKE Burst V1 / V9 / V13.1

enum BurstTone: Equatable {
    case bull
    case bear
    case gold
    case blue
    case ink
    case muted
    case htf
    case custom(UInt32)
}

struct BurstPanelRow: Equatable {
    let label: String
    let value: String
    let tone: BurstTone
}

struct BurstZoneBox: Equatable {
    let startTime: Double
    let endTime: Double
    let top: Double
    let bottom: Double
}

enum BurstLabelAnchor: Equatable {
    case above     // label_down pointing down at price
    case below     // label_up pointing up at price
    case left      // label_left placed to the right of anchor
    case none      // plain text centered at anchor
}

struct BurstChartLabel: Equatable {
    let time: Double
    let price: Double
    let text: String
    let anchor: BurstLabelAnchor
    let bgHex: UInt32?
    let bgOpacity: Double
    let textHex: UInt32
    let small: Bool
    let bold: Bool
}

struct BurstGuideLine: Equatable {
    let startTime: Double
    let endTime: Double
    let price: Double
    let colorHex: UInt32
    let opacity: Double
    let dashed: Bool
    let lineWidth: CGFloat
}

struct BurstRRBoxGroup: Equatable {
    let side: Int
    let startTime: Double
    let endTime: Double
    let entry: Double
    let stop: Double
    let rewardExtent: Double
    let maxPeakR: Double
    let ended: Bool
    let exitPrice: Double?
    let exitGrossR: Double?
    let hidden: Bool
    let targetLines: [BurstGuideLine]
    let targetLabels: [BurstChartLabel]
    let milestoneLines: [BurstGuideLine]
    let milestoneLabels: [BurstChartLabel]
    let entryTagText: String
    let stopTagText: String
    let peakTagText: String
}

struct BurstSubPaneMarker: Equatable {
    let barIndex: Int
    let time: Double
    let value: Double
    let isBullish: Bool
    let caption: String?
}

struct BurstSubPaneData: Equatable {
    let times: [Double]
    let md: [Double]
    let sb: [Double]
    /// Non-NaN at 0.0 when V1 quiet zone is qualified.
    let quietZeroLine: [Double]
    let markers: [BurstSubPaneMarker]
    let panelRows: [BurstPanelRow]
    let secondaryPanelRows: [BurstPanelRow]
    let hideOscillator: Bool

    static let empty = BurstSubPaneData(
        times: [],
        md: [],
        sb: [],
        quietZeroLine: [],
        markers: [],
        panelRows: [],
        secondaryPanelRows: [],
        hideOscillator: false
    )
}

struct BurstSixMASnapshot: Equatable {
    let s20: [Double]
    let e20: [Double]
    let s60: [Double]
    let e60: [Double]
    let s120: [Double]
    let e120: [Double]

    static let empty = BurstSixMASnapshot(s20: [], e20: [], s60: [], e60: [], s120: [], e120: [])
}

struct BurstBBChannelSnapshot: Equatable {
    let upper: [Double]
    let lower: [Double]
    let basis: [Double]
    let compressed: [Bool]

    static let empty = BurstBBChannelSnapshot(upper: [], lower: [], basis: [], compressed: [])
}

// MARK: - 1. SPIKE 强劲爆发 V1 (`spike_burst_v1.pine`)

struct SpikeBurstV1Snapshot: Equatable {
    let fingerprint: String
    let times: [Double]
    let sixMA: BurstSixMASnapshot
    let zones: [BurstZoneBox]
    let visibleProtection: [Double]
    let visibleProtectionArmed: [Bool]
    let visibleInitial: [Double]
    let visibleEntry: [Double]
    let labels: [BurstChartLabel]
    let liveProtectionTag: BurstChartLabel?
    let barColors: [UInt32?]
    let subPane: BurstSubPaneData

    static let empty = SpikeBurstV1Snapshot(
        fingerprint: "",
        times: [],
        sixMA: .empty,
        zones: [],
        visibleProtection: [],
        visibleProtectionArmed: [],
        visibleInitial: [],
        visibleEntry: [],
        labels: [],
        liveProtectionTag: nil,
        barColors: [],
        subPane: .empty
    )

    var isEmpty: Bool { times.isEmpty }
}

enum SpikeBurstV1Engine {
    static let bullHex: UInt32 = 0x008F82
    static let bearHex: UInt32 = 0xD34B66
    static let goldHex: UInt32 = 0xAD7B29
    static let blueHex: UInt32 = 0x4679C9

    static func compute(
        candles: [Candle],
        period: CandlePeriod,
        settings: SpikeBurstV1Settings = .default,
        cutoffTime: Double? = nil,
        isLastBarLive: Bool = false
    ) -> SpikeBurstV1Snapshot {
        let filtered: [Candle] = {
            guard let cutoff = cutoffTime else { return candles }
            return candles.filter { $0.time < cutoff }
        }()
        let n = filtered.count
        guard let first = filtered.first, let last = filtered.last else { return .empty }
        let fp = "\(n)|\(period.rawValue)|\(first.time)|\(last.time)|\(last.close)|\(last.high)|\(last.low)|\(isLastBarLive)|\(settings.fingerprint)"

        let tick = SpikeIndicatorMath.estimateMintick(candles: filtered)
        let closes = filtered.map(\.close)
        let highs = filtered.map(\.high)
        let lows = filtered.map(\.low)
        let volumes = filtered.map(\.volume)

        let imacd = SpikeIndicatorMath.imacd(candles: filtered, maLen: settings.maLen, sigLen: settings.sigLen)
        let tr = SpikeIndicatorMath.trueRange(filtered)
        let atr = SpikeIndicatorMath.smma(tr, length: 14)
        let six = SpikeIndicatorMath.sixMA(closes: closes)

        var width = Array(repeating: Double.nan, count: n)
        for i in 0..<n {
            if atr[i].isFinite && atr[i] > 0 && six.ropeHigh[i].isFinite && six.ropeLow[i].isFinite {
                width[i] = (six.ropeHigh[i] - six.ropeLow[i]) / atr[i]
            }
        }
        let widthPrev = [Double.nan] + Array(width.dropLast())
        let flipsPrev = [Double.nan] + Array(six.flips.dropLast())
        let pastWidth = SpikeIndicatorMath.sma(widthPrev, length: settings.denseLen)
        let pastCrosses = SpikeIndicatorMath.rollingSum(flipsPrev, length: settings.denseLen)

        let volPrev = [Double.nan] + Array(volumes.dropLast())
        let pastVolume = SpikeIndicatorMath.rollingMedian(volPrev, length: 20)
        var rv = Array(repeating: Double.nan, count: n)
        var expansion = Array(repeating: Double.nan, count: n)
        for i in 0..<n {
            if volumes[i].isFinite && pastVolume[i].isFinite && pastVolume[i] > 0 {
                rv[i] = volumes[i] / pastVolume[i]
            }
            if i > 0 && tr[i].isFinite && atr[i - 1].isFinite && atr[i - 1] > 0 {
                expansion[i] = tr[i] / atr[i - 1]
            }
        }
        let recentLow = SpikeIndicatorMath.rollingLowest(lows, length: settings.stopLen)
        let recentHigh = SpikeIndicatorMath.rollingHighest(highs, length: settings.stopLen)
        let warmupMin = max(340, 10 * settings.maLen)

        // Pure helper closures (1:1 Pine)
        func fPriceBurst(side: Int, i: Int, zoneHigh: Double, zoneLow: Double) -> Bool {
            let b = filtered[i]
            let span = b.high - b.low
            guard span > 0, i > 0,
                  rv[i].isFinite, expansion[i].isFinite,
                  imacd.middle[i].isFinite, imacd.middle[i - 1].isFinite,
                  imacd.md[i].isFinite, imacd.sb[i].isFinite,
                  six.ropeHigh[i].isFinite, six.ropeLow[i].isFinite,
                  zoneHigh.isFinite, zoneLow.isFinite else { return false }
            let body = abs(b.close - b.open) / span
            let endPos = side == 1 ? (b.close - b.low) / span : (b.high - b.close) / span
            let directional: Bool = side == 1
                ? (b.close > b.open && b.close > zoneHigh && b.close > six.ropeHigh[i] && imacd.md[i] >= 0 && imacd.md[i] >= imacd.sb[i] && imacd.middle[i] > imacd.middle[i - 1])
                : (b.close < b.open && b.close < zoneLow && b.close < six.ropeLow[i] && imacd.md[i] <= 0 && imacd.md[i] <= imacd.sb[i] && imacd.middle[i] < imacd.middle[i - 1])
            return directional && rv[i] >= settings.minVolume && expansion[i] >= settings.minExpansion && body >= settings.minBody && endPos >= settings.minEnd
        }

        func fBurst(side: Int, i: Int, zoneHigh: Double, zoneLow: Double) -> Bool {
            let b = filtered[i]
            let span = b.high - b.low
            guard span > 0, i > 0,
                  rv[i].isFinite, expansion[i].isFinite,
                  imacd.md[i].isFinite, imacd.md[i - 1].isFinite, imacd.sb[i].isFinite,
                  six.ropeHigh[i].isFinite, six.ropeLow[i].isFinite,
                  zoneHigh.isFinite, zoneLow.isFinite else { return false }
            let body = abs(b.close - b.open) / span
            let endPos = side == 1 ? (b.close - b.low) / span : (b.high - b.close) / span
            let directional: Bool = side == 1
                ? (b.close > b.open && b.close > zoneHigh && b.close > six.ropeHigh[i] && imacd.md[i] > 0 && imacd.md[i] > imacd.sb[i] && imacd.md[i] > imacd.md[i - 1])
                : (b.close < b.open && b.close < zoneLow && b.close < six.ropeLow[i] && imacd.md[i] < 0 && imacd.md[i] < imacd.sb[i] && imacd.md[i] < imacd.md[i - 1])
            return directional && rv[i] >= settings.minVolume && expansion[i] >= settings.minExpansion && body >= settings.minBody && endPos >= settings.minEnd
        }

        func fWindow(age: Int, side: Int, md: Double, band: Double, c: Double, zoneHigh: Double, zoneLow: Double) -> Bool {
            guard age >= 0 && age < settings.opportunity && md.isFinite && band.isFinite else { return false }
            if side == 1 { return md > band && c >= zoneLow }
            if side == -1 { return md < -band && c <= zoneHigh }
            return false
        }

        // State machine
        var quietCount = 0
        var frozenBand = Double.nan
        var quietHigh = Double.nan
        var quietLow = Double.nan
        var activeZoneIdx: Int? = nil
        var zones: [BurstZoneBox] = []

        var pendingSide = 0
        var releasedAt: Int? = nil
        var launchHigh = Double.nan
        var launchLow = Double.nan
        var launchBand = Double.nan

        var trendSide = 0
        var entryBar: Int? = nil
        var entry = Double.nan
        var initialStop = Double.nan
        var risk = Double.nan
        var protection = Double.nan
        var peakR = 0.0
        var currentR = Double.nan
        var trailArmed = false
        var stateText = "等待蓄势"

        var visProt = Array(repeating: Double.nan, count: n)
        var visProtArmed = Array(repeating: false, count: n)
        var visInit = Array(repeating: Double.nan, count: n)
        var visEntry = Array(repeating: Double.nan, count: n)
        var quietZero = Array(repeating: Double.nan, count: n)
        var barColors = Array<UInt32?>(repeating: nil, count: n)
        var labels: [BurstChartLabel] = []
        var subMarkers: [BurstSubPaneMarker] = []
        var liveProtTag: BurstChartLabel? = nil
        var lastReady = false

        let confirmedEnd = isLastBarLive ? max(0, n - 1) : n

        for i in 0..<n {
            let b = filtered[i]
            let isConfirmed = (i < confirmedEnd)
            let ready = i >= warmupMin && i > 0 && atr[i - 1].isFinite && atr[i - 1] > 0 && imacd.sb[i].isFinite && pastWidth[i].isFinite
            if i == n - 1 { lastReady = ready }

            // Historical line at bar t is the protection actually active DURING t
            if trendSide != 0 {
                visProt[i] = protection
                visProtArmed[i] = trailArmed
                visInit[i] = initialStop
                visEntry[i] = entry
            }

            var burstUp = false
            var burstDown = false

            if isConfirmed && ready {
                var endedThisBar = false
                if trendSide != 0, let eb = entryBar, i > eb {
                    let sideBefore = trendSide
                    let oldPeak = peakR
                    let p = SpikeIndicatorMath.burstPath(
                        side: trendSide, entry: entry, risk: risk,
                        priorProtection: protection, priorPeak: peakR, wasArmed: trailArmed,
                        open: b.open, high: b.high, low: b.low, close: b.close,
                        atr: atr[i], activationR: settings.armR, distanceAtr: settings.trailAtr, tick: tick
                    )
                    protection = p.protection
                    peakR = p.peakR
                    currentR = p.currentR
                    trailArmed = p.armed
                    if !p.alive {
                        endedThisBar = true
                        trendSide = 0
                        pendingSide = 0
                        stateText = "保护触及 · 本段结束"
                        labels.append(BurstChartLabel(
                            time: b.time, price: p.exitPrice,
                            text: "保护触及\n\(PriceFormatter.format(p.exitPrice)) · \(String(format: "%.2f", currentR))R参考",
                            anchor: sideBefore == 1 ? .above : .below,
                            bgHex: 0x333844, bgOpacity: 0.22, textHex: 0xD1D4DC, small: true, bold: false
                        ))
                    } else {
                        stateText = trailArmed ? "趋势跟踪" : "爆发后 · 初始保护"
                        if settings.showMilestones {
                            let level: Double? = (oldPeak < 10 && peakR >= 10) ? 10 : (oldPeak < 5 && peakR >= 5) ? 5 : (oldPeak < 3 && peakR >= 3) ? 3 : nil
                            if let lvl = level {
                                let col = sideBefore == 1 ? bullHex : bearHex
                                labels.append(BurstChartLabel(
                                    time: b.time, price: sideBefore == 1 ? b.high : b.low,
                                    text: "\(Int(lvl))R 已到",
                                    anchor: sideBefore == 1 ? .above : .below,
                                    bgHex: col, bgOpacity: 0.16, textHex: col, small: true, bold: false
                                ))
                            }
                        }
                    }
                }

                let band = (quietCount >= settings.minQuiet && frozenBand.isFinite) ? frozenBand : (settings.nearAtr * atr[i - 1])
                let canLead = quietCount >= settings.minQuiet && pendingSide == 0 && trendSide == 0 && !endedThisBar
                    && pastWidth[i] <= settings.denseWidth && (pastCrosses[i].isFinite && pastCrosses[i] >= Double(settings.denseCrosses))
                let leadUp = canLead && settings.direction != .short && fPriceBurst(side: 1, i: i, zoneHigh: quietHigh, zoneLow: quietLow)
                let leadDown = canLead && settings.direction != .long && fPriceBurst(side: -1, i: i, zoneHigh: quietHigh, zoneLow: quietLow)
                let leadingSide = leadUp ? 1 : (leadDown ? -1 : 0)

                let mdVal = imacd.md[i]
                let sbVal = imacd.sb[i]
                let near = pendingSide == 0 && mdVal.isFinite && sbVal.isFinite && max(abs(mdVal), abs(sbVal)) <= band

                if leadingSide != 0 {
                    pendingSide = leadingSide
                    releasedAt = i
                    launchHigh = quietHigh
                    launchLow = quietLow
                    launchBand = band
                    quietCount = 0
                    frozenBand = Double.nan
                    quietHigh = Double.nan
                    quietLow = Double.nan
                    activeZoneIdx = nil
                } else if near {
                    pendingSide = 0
                    quietCount += 1
                    quietHigh = quietCount == 1 ? b.high : max(quietHigh, b.high)
                    quietLow = quietCount == 1 ? b.low : min(quietLow, b.low)
                    if quietCount == settings.minQuiet {
                        frozenBand = band
                        if settings.showZone {
                            zones.append(BurstZoneBox(startTime: b.time, endTime: b.time, top: quietHigh, bottom: quietLow))
                            if zones.count > max(1, settings.keepZones) {
                                zones.removeFirst()
                            }
                            activeZoneIdx = zones.count - 1
                        }
                    }
                    if quietCount >= settings.minQuiet, let zIdx = activeZoneIdx, zIdx < zones.count {
                        let old = zones[zIdx]
                        zones[zIdx] = BurstZoneBox(startTime: old.startTime, endTime: b.time, top: quietHigh, bottom: quietLow)
                    }
                    if trendSide == 0 && !endedThisBar {
                        stateText = quietCount >= settings.minQuiet ? "蓄势就绪 · 等待爆发" : "近零整理"
                    }
                } else {
                    if quietCount >= settings.minQuiet {
                        let dense = pastWidth[i] <= settings.denseWidth && (pastCrosses[i].isFinite && pastCrosses[i] >= Double(settings.denseCrosses))
                        let side = mdVal > band ? 1 : (mdVal < -band ? -1 : 0)
                        let allowed = side == 1 ? (settings.direction != .short) : (side == -1 ? (settings.direction != .long) : false)
                        if dense && allowed && trendSide == 0 && !endedThisBar {
                            pendingSide = side
                            releasedAt = i
                            launchHigh = quietHigh
                            launchLow = quietLow
                            launchBand = band
                        } else if trendSide == 0 && !endedThisBar {
                            stateText = dense ? "方向或主线未通过" : "释放 · 密集未通过"
                        }
                    }
                    quietCount = 0
                    frozenBand = Double.nan
                    quietHigh = Double.nan
                    quietLow = Double.nan
                    activeZoneIdx = nil
                }

                if pendingSide != 0 && trendSide == 0 && !endedThisBar, let rel = releasedAt {
                    let age = i - rel
                    let validWin = leadingSide != 0 || fWindow(age: age, side: pendingSide, md: mdVal, band: launchBand, c: b.close, zoneHigh: launchHigh, zoneLow: launchLow)
                    if !validWin {
                        pendingSide = 0
                        stateText = "窗口结束 · 等待新蓄势"
                    } else {
                        stateText = "待爆发 · \(age + 1)/\(settings.opportunity)"
                        let isBurst = leadingSide != 0 || fBurst(side: pendingSide, i: i, zoneHigh: launchHigh, zoneLow: launchLow)
                        if isBurst {
                            let side = pendingSide
                            burstUp = (side == 1)
                            burstDown = (side == -1)
                            let rOut = SpikeIndicatorMath.burstRisk(
                                side: side, entry: b.close,
                                extreme: side == 1 ? recentLow[i] : recentHigh[i],
                                atr: atr[i], floorAtr: settings.riskFloor, bufferAtr: settings.stopBuffer, tick: tick
                            )
                            entry = b.close
                            initialStop = rOut.stop
                            risk = rOut.risk
                            protection = rOut.stop
                            entryBar = i
                            peakR = 0.0
                            currentR = rOut.valid ? 0.0 : Double.nan
                            trailArmed = false
                            trendSide = rOut.valid ? side : 0
                            pendingSide = 0
                            stateText = rOut.valid ? "强劲爆发 · 初始保护" : "爆发 · 风险参考不可用"
                            let sigCol = side == 1 ? bullHex : bearHex
                            let timing = leadingSide != 0 ? "量价启动" : "释放确认"
                            labels.append(BurstChartLabel(
                                time: b.time, price: side == 1 ? b.low : b.high,
                                text: (side == 1 ? "↑ 强劲爆发" : "↓ 强劲爆发") + "\n\(PriceFormatter.format(b.close)) · \(timing)",
                                anchor: side == 1 ? .below : .above,
                                bgHex: sigCol, bgOpacity: 0.92, textHex: 0xFFFFFF, small: false, bold: true
                            ))
                            subMarkers.append(BurstSubPaneMarker(
                                barIndex: i, time: b.time, value: mdVal,
                                isBullish: side == 1,
                                caption: side == 1 ? "↑ 爆发" : "↓ 爆发"
                            ))
                        }
                    }
                }

                if settings.showRisk && trendSide != 0 && protection.isFinite && risk.isFinite && entry > 0 {
                    liveProtTag = BurstChartLabel(
                        time: b.time + period.seconds * 2.0,
                        price: protection,
                        text: (trailArmed ? "下根跟踪保护 " : "下根初始保护 ") + PriceFormatter.format(protection)
                            + String(format: "\n初始风险 %.2f%% · 峰值 %.2fR（未兑现）", 100.0 * risk / entry, peakR),
                        anchor: .left, bgHex: 0x161922, bgOpacity: 0.90, textHex: 0xE5E7EB, small: true, bold: false
                    )
                } else if trendSide == 0 {
                    liveProtTag = nil
                }
            }

            if quietCount >= settings.minQuiet {
                quietZero[i] = 0.0
            }
            if burstUp {
                barColors[i] = 0x00CBB1
            } else if burstDown {
                barColors[i] = 0xF05A78
            }
        }

        // Unclosed oscillator tip holds previous confirmed value
        var shownMd = imacd.md
        var shownSb = imacd.sb
        if isLastBarLive && n >= 2 {
            shownMd[n - 1] = imacd.md[n - 2]
            shownSb[n - 1] = imacd.sb[n - 2]
        }

        let statIdx = (isLastBarLive && n >= 2) ? (n - 2) : (n - 1)
        let rvStr = rv[statIdx].isFinite ? String(format: "%.2f×", rv[statIdx]) : "—"
        let expStr = expansion[statIdx].isFinite ? String(format: "%.2f×", expansion[statIdx]) : "—"
        let pathStr = currentR.isFinite
            ? String(format: "%.2fR / %.2fR", currentR, peakR)
            : (entry.isFinite ? "风险参考不可用" : "等待信号")

        let panelRows: [BurstPanelRow] = [
            BurstPanelRow(label: "SPIKE / BURST", value: lastReady ? stateText : "预热 / 数据不足", tone: trendSide == 1 ? .bull : (trendSide == -1 ? .bear : .gold)),
            BurstPanelRow(label: "量比 / TR扩张", value: "\(rvStr) / \(expStr)", tone: .ink),
            BurstPanelRow(label: "路径参考 / 峰值", value: pathStr, tone: .ink),
            BurstPanelRow(label: "收盘确认", value: "无固定止盈 · 峰值未兑现", tone: .muted),
        ]

        return SpikeBurstV1Snapshot(
            fingerprint: fp,
            times: filtered.map(\.time),
            sixMA: BurstSixMASnapshot(s20: six.s20, e20: six.e20, s60: six.s60, e60: six.e60, s120: six.s120, e120: six.e120),
            zones: zones,
            visibleProtection: visProt,
            visibleProtectionArmed: visProtArmed,
            visibleInitial: visInit,
            visibleEntry: visEntry,
            labels: labels,
            liveProtectionTag: liveProtTag,
            barColors: barColors,
            subPane: BurstSubPaneData(
                times: filtered.map(\.time),
                md: shownMd,
                sb: shownSb,
                quietZeroLine: quietZero,
                markers: subMarkers,
                panelRows: panelRows,
                secondaryPanelRows: [],
                hideOscillator: false
            )
        )
    }
}

// MARK: - 2. SPIKE V9 · 标的量能时段过滤 (`spike_burst_v9.pine`)

struct SpikeV9SignalTriangle: Equatable {
    let barIndex: Int
    let time: Double
    let price: Double
    let isLong: Bool
}

struct SpikeBurstV9Snapshot: Equatable {
    let fingerprint: String
    let times: [Double]
    let sixMA: BurstSixMASnapshot
    let bb: BurstBBChannelSnapshot
    let visibleProtection: [Double]
    let visibleProtectionArmed: [Bool]
    let visibleInitial: [Double]
    let visibleEntry: [Double]
    let triangles: [SpikeV9SignalTriangle]
    let labels: [BurstChartLabel]
    let rrGroups: [BurstRRBoxGroup]
    let barColors: [UInt32?]
    let subPane: BurstSubPaneData

    static let empty = SpikeBurstV9Snapshot(
        fingerprint: "",
        times: [],
        sixMA: .empty,
        bb: .empty,
        visibleProtection: [],
        visibleProtectionArmed: [],
        visibleInitial: [],
        visibleEntry: [],
        triangles: [],
        labels: [],
        rrGroups: [],
        barColors: [],
        subPane: .empty
    )

    var isEmpty: Bool { times.isEmpty }
}

/// Shared V4 -> V6 -> V7 -> V8 -> V9 per-bar core evaluation so V9 and V13.1 stay 100% consistent without code duplication.
struct SpikeV9CoreResult {
    let candles: [Candle]
    let tick: Double
    let imacd: SpikeIndicatorMath.IMACDSeries
    let tr: [Double]
    let atr: [Double]
    let six: SpikeIndicatorMath.SixMASeries
    let bbUpper: [Double]
    let bbLower: [Double]
    let bbBasis: [Double]
    let bbBandReady: [Bool]
    let bbCompressed: [Bool]
    let bbEntryAllowed: [Bool]
    let pricesValid: [Bool]
    let dataGap: [Bool]
    let ready: [Bool]
    let rv: [Double]
    let recentLow: [Double]
    let recentHigh: [Double]
    let rawSignalSide: [Int]
    let confirmedLong: [Bool]
    let confirmedShort: [Bool]
    let legacyParentHigh: [Double]
    let legacyParentLow: [Double]
    let baseAsset: String
    let v9BundleAllowed: [Bool]
    let v8EntryAllowed: [Bool]
    let ropeDistanceAtr: [Double]
    let lastV9Reasons: String
    let lastV9Rv: Double
    let lastV9RiskFraction: Double
    let lastV9CostR: Double
    let signalReferenceRiskFraction: [Double]
    let signalReferenceCostR: [Double]
}

enum SpikeBurstV9Engine {
    static let bullHex: UInt32 = 0x008F82
    static let bearHex: UInt32 = 0xD34B66
    static let goldHex: UInt32 = 0xAD7B29
    static let blueHex: UInt32 = 0x4679C9

    static let maLen = 34
    static let sigLen = 9
    static let denseLen = 12
    static let denseWidth = 3.0
    static let denseCrosses = 2
    static let breakoutLookback = 12
    static let cooldownBars = 12
    static let confirmMaxAge = 3
    static let minAdvance = 1.5
    static let minVolume = 1.5
    static let minBody = 0.55
    static let minEnd = 0.75
    static let stopLen = 5
    static let stopBuffer = 0.2
    static let riskFloor = 2.0
    static let armR = 2.0
    static let maxRopeDistanceAtr = 3.0
    static let maxVolumeRatio = 50.0
    static let roundTripCost = 0.002

    static func evaluateCore(
        symbol: String,
        candles: [Candle],
        period: CandlePeriod,
        useBbFilter: Bool,
        bbLength: Int,
        bbMult: Double,
        useOverheatFilter: Bool,
        extraEntryFilter: ((Int, Int) -> (allowed: Bool, reason: String))? = nil,
        isLastBarLive: Bool = false
    ) -> SpikeV9CoreResult {
        let n = candles.count
        let tick = SpikeIndicatorMath.estimateMintick(candles: candles)
        let closes = candles.map(\.close)
        let highs = candles.map(\.high)
        let lows = candles.map(\.low)
        let volumes = candles.map(\.volume)

        var pricesValid = Array(repeating: false, count: n)
        var dataGap = Array(repeating: false, count: n)
        for i in 0..<n {
            pricesValid[i] = SpikeIndicatorMath.isValidBar(candles[i])
            if i > 0 {
                let dt = candles[i].time - candles[i - 1].time
                dataGap[i] = abs(dt - period.seconds) > 1.0 || !pricesValid[i] || !pricesValid[i - 1]
            }
        }

        // V7 BB Compression channel
        let bbLen = max(2, bbLength)
        let bbBasis = SpikeIndicatorMath.sma(closes, length: bbLen)
        let bbStdev = SpikeIndicatorMath.stdev(closes, length: bbLen, biased: true)
        var bbUpper = Array(repeating: Double.nan, count: n)
        var bbLower = Array(repeating: Double.nan, count: n)
        var bbWidth = Array(repeating: Double.nan, count: n)
        var bbSegBars = Array(repeating: 0, count: n)
        var bbBandReady = Array(repeating: false, count: n)

        for i in 0..<n {
            bbSegBars[i] = !pricesValid[i] ? 0 : (dataGap[i] ? 1 : (i > 0 ? bbSegBars[i - 1] + 1 : 1))
            if bbBasis[i].isFinite && bbStdev[i].isFinite {
                bbUpper[i] = bbBasis[i] + bbMult * bbStdev[i]
                bbLower[i] = bbBasis[i] - bbMult * bbStdev[i]
                if abs(bbBasis[i]) > 1e-12 {
                    bbWidth[i] = (bbUpper[i] - bbLower[i]) / abs(bbBasis[i])
                }
            }
            bbBandReady[i] = pricesValid[i] && bbSegBars[i] >= bbLen && bbBasis[i].isFinite && bbStdev[i].isFinite
        }
        let bbWidthPrev = [Double.nan] + Array(bbWidth.dropLast())
        let bbP10 = SpikeIndicatorMath.rollingPercentileLinearInterpolation(bbWidthPrev, length: 500, percentage: 10.0)
        var bbCompressed = Array(repeating: false, count: n)
        var bbEntryAllowed = Array(repeating: true, count: n)
        for i in 0..<n {
            let bbReady = bbBandReady[i] && bbSegBars[i] >= bbLen + 500 && bbP10[i].isFinite
            bbCompressed[i] = bbReady && bbWidth[i].isFinite && bbWidth[i] <= bbP10[i]
            let admReady = bbReady && bbSegBars[i] >= bbLen + 500 + 12
            var recentComp = false
            if admReady && i >= 12 {
                for off in 1...10 {
                    if bbCompressed[i - off] && bbCompressed[i - off - 1] && bbCompressed[i - off - 2] {
                        recentComp = true
                        break
                    }
                }
            }
            bbEntryAllowed[i] = !useBbFilter || (admReady && recentComp)
        }

        // Upstream IMACD, ATR, Six MA, Density, Volume Median
        var segmentIndex = Array(repeating: 0, count: n)
        for i in 0..<n {
            segmentIndex[i] = (dataGap[i] || !pricesValid[i]) ? 0 : (i > 0 ? segmentIndex[i - 1] + 1 : 0)
        }
        let tr = SpikeIndicatorMath.trueRange(candles)
        let imacd = SpikeIndicatorMath.imacd(candles: candles, maLen: maLen, sigLen: sigLen)
        let atr = SpikeIndicatorMath.smma(tr, length: 14)
        let six = SpikeIndicatorMath.sixMA(closes: closes)

        var width = Array(repeating: Double.nan, count: n)
        for i in 0..<n {
            if atr[i].isFinite && atr[i] > 0 && six.ropeHigh[i].isFinite && six.ropeLow[i].isFinite {
                width[i] = (six.ropeHigh[i] - six.ropeLow[i]) / atr[i]
            }
        }
        let widthPrev = [Double.nan] + Array(width.dropLast())
        let flipsPrev = [Double.nan] + Array(six.flips.dropLast())
        let pastWidth = SpikeIndicatorMath.sma(widthPrev, length: denseLen)
        let pastCrosses = SpikeIndicatorMath.rollingSum(flipsPrev, length: denseLen)

        let warmupMin = max(340, 10 * maLen)
        var baseReady = Array(repeating: false, count: n)
        var ready = Array(repeating: false, count: n)
        for i in 0..<n {
            baseReady[i] = pricesValid[i] && i >= warmupMin && i > 0 && atr[i - 1].isFinite && atr[i - 1] > 0 && imacd.sb[i].isFinite && pastWidth[i].isFinite
            ready[i] = baseReady[i] && segmentIndex[i] >= breakoutLookback
        }

        // Segment-bounded validVolumes median(20)
        var validVols: [Double] = []
        validVols.reserveCapacity(21)
        var volumeMedian = Array(repeating: Double.nan, count: n)
        var rv = Array(repeating: Double.nan, count: n)
        for i in 0..<n {
            if i == 0 || dataGap[i] { validVols.removeAll(keepingCapacity: true) }
            let v = volumes[i]
            if v.isFinite && v >= 0 {
                validVols.append(v)
                if validVols.count > 20 { validVols.removeFirst() }
            }
            if validVols.count == 20 {
                volumeMedian[i] = SpikeIndicatorMath.median(validVols)
            }
            if i > 0 && volumeMedian[i - 1].isFinite && volumeMedian[i - 1] > 0 && v.isFinite {
                rv[i] = v / volumeMedian[i - 1]
            }
        }

        let recentLow = SpikeIndicatorMath.rollingLowest(lows, length: stopLen)
        let recentHigh = SpikeIndicatorMath.rollingHighest(highs, length: stopLen)

        var denseFlags = Array(repeating: 0.0, count: n)
        for i in 0..<n {
            if baseReady[i] && segmentIndex[i] >= denseLen && pastWidth[i] <= denseWidth && pastCrosses[i].isFinite && pastCrosses[i] >= Double(denseCrosses) {
                denseFlags[i] = 1.0
            }
        }
        let densePrev = [0.0] + Array(denseFlags.dropLast())
        let denseHitsRaw = SpikeIndicatorMath.rollingSum(densePrev, length: breakoutLookback)

        let highPrev = [Double.nan] + Array(highs.dropLast())
        let lowPrev = [Double.nan] + Array(lows.dropLast())
        let priorHigh = SpikeIndicatorMath.rollingHighest(highPrev, length: breakoutLookback)
        let priorLow = SpikeIndicatorMath.rollingLowest(lowPrev, length: breakoutLookback)

        let volSum3 = SpikeIndicatorMath.rollingSum(volumes, length: 3)

        func directionalCandle(side: Int, i: Int) -> Bool {
            let b = candles[i]
            let span = b.high - b.low
            guard span > 0 && pricesValid[i] else { return false }
            let body = abs(b.close - b.open) / span
            let endPos = side == 1 ? (b.close - b.low) / span : (b.high - b.close) / span
            let dir = side == 1 ? (b.close > b.open) : (b.close < b.open)
            return dir && body >= minBody && endPos >= minEnd
        }

        var longShape = Array(repeating: false, count: n)
        var shortShape = Array(repeating: false, count: n)
        for i in 0..<n {
            longShape[i] = directionalCandle(side: 1, i: i)
            shortShape[i] = directionalCandle(side: -1, i: i)
        }

        // State machines (V4 long/short + V6 long/short + V8/V9)
        var prevEarlyLong = false
        var lastAccLong: Int? = nil
        var parentBarLong: Int? = nil
        var parentHighLong = Double.nan
        var parentLowLong = Double.nan
        var parentConfLong = false

        var prevEarlyShort = false
        var lastAccShort: Int? = nil
        var parentBarShort: Int? = nil
        var parentHighShort = Double.nan
        var parentLowShort = Double.nan
        var parentConfShort = false

        var bodySupportLong: Int? = nil
        var legacyPHLong = Double.nan
        var legacyPLLong = Double.nan
        var structPendingLong = false
        var launchEvLong = false

        var bodySupportShort: Int? = nil
        var legacyPHShort = Double.nan
        var legacyPLShort = Double.nan
        var structPendingShort = false
        var launchEvShort = false

        let baseAsset = SpikeIndicatorMath.baseCurrency(from: symbol)
        let baseAssetKnown = !baseAsset.isEmpty
        let baseAllowed = baseAssetKnown && baseAsset != "USDC"

        var rawSignalSide = Array(repeating: 0, count: n)
        var confirmedLong = Array(repeating: false, count: n)
        var confirmedShort = Array(repeating: false, count: n)
        var legacyPHOut = Array(repeating: Double.nan, count: n)
        var legacyPLOut = Array(repeating: Double.nan, count: n)
        var v9BundleArr = Array(repeating: false, count: n)
        var v8AllowedArr = Array(repeating: true, count: n)
        var ropeDistArr = Array(repeating: Double.nan, count: n)
        var sigRiskFrac = Array(repeating: Double.nan, count: n)
        var sigCostR = Array(repeating: Double.nan, count: n)

        var lastV9Reasons = "尚无原始确认"
        var lastV9Rv = Double.nan
        var lastV9RiskFraction = Double.nan
        var lastV9CostR = Double.nan

        let confirmedEnd = isLastBarLive ? max(0, n - 1) : n

        for i in 0..<n {
            let b = candles[i]
            let isConfirmed = (i < confirmedEnd)
            let recentDense = segmentIndex[i] >= breakoutLookback && denseHitsRaw[i].isFinite && denseHitsRaw[i] > 0
            let move3 = i >= 3 ? (b.close - closes[i - 3]) : Double.nan
            let advance3 = (i >= 3 && atr[i - 3].isFinite && atr[i - 3] > 0) ? (move3 / atr[i - 3]) : Double.nan
            let volBase3 = i >= 3 ? volumeMedian[i - 3] : Double.nan
            let volKnown3 = i >= 2 && volumes[i].isFinite && volumes[i - 1].isFinite && volumes[i - 2].isFinite
            let volumeRatio3 = (volKnown3 && volBase3.isFinite && volBase3 > 0) ? (volSum3[i] / (3.0 * volBase3)) : Double.nan

            let earlyRaw = ready[i] && priorHigh[i].isFinite && six.s20[i].isFinite && six.e20[i].isFinite
                && b.close > priorHigh[i] && b.close > max(six.s20[i], six.e20[i])
            let confirmQuality = ready[i] && recentDense && advance3.isFinite && advance3 >= minAdvance
                && volumeRatio3.isFinite && volumeRatio3 >= minVolume
                && imacd.md[i].isFinite && imacd.sb[i].isFinite && imacd.md[i] >= imacd.sb[i]
                && i > 0 && imacd.middle[i].isFinite && imacd.middle[i - 1].isFinite && imacd.middle[i] > imacd.middle[i - 1]

            let earlyShortRaw = ready[i] && priorLow[i].isFinite && six.s20[i].isFinite && six.e20[i].isFinite
                && b.close < priorLow[i] && b.close < min(six.s20[i], six.e20[i])
            let confirmShortQuality = ready[i] && recentDense && advance3.isFinite && advance3 <= -minAdvance
                && volumeRatio3.isFinite && volumeRatio3 >= minVolume
                && imacd.md[i].isFinite && imacd.sb[i].isFinite && imacd.md[i] <= imacd.sb[i]
                && i > 0 && imacd.middle[i].isFinite && imacd.middle[i - 1].isFinite && imacd.middle[i] < imacd.middle[i - 1]

            let longEvNow = longShape[i] && advance3.isFinite && advance3 >= minAdvance && volumeRatio3.isFinite && volumeRatio3 >= minVolume
            let shortEvNow = shortShape[i] && advance3.isFinite && advance3 <= -minAdvance && volumeRatio3.isFinite && volumeRatio3 >= minVolume
            let longWinShape = longShape[i] || (i >= 1 && longShape[i - 1]) || (i >= 2 && longShape[i - 2])
            let shortWinShape = shortShape[i] || (i >= 1 && shortShape[i - 1]) || (i >= 2 && shortShape[i - 2])
            let longSeedEv = longWinShape && advance3.isFinite && advance3 >= minAdvance && volumeRatio3.isFinite && volumeRatio3 >= minVolume
            let shortSeedEv = shortWinShape && advance3.isFinite && advance3 <= -minAdvance && volumeRatio3.isFinite && volumeRatio3 >= minVolume

            var legConfLong = false
            var legConfPHLong = Double.nan
            var legConfPLLong = Double.nan
            var legConfShort = false
            var legConfPHShort = Double.nan
            var legConfPLShort = Double.nan

            if isConfirmed {
                // Legacy Long
                if dataGap[i] {
                    lastAccLong = nil; prevEarlyLong = false; parentBarLong = nil
                    parentHighLong = Double.nan; parentLowLong = Double.nan; parentConfLong = false
                }
                let cdLong = lastAccLong == nil || (i - lastAccLong! >= cooldownBars)
                let legEarlyLong = earlyRaw && !prevEarlyLong && cdLong
                prevEarlyLong = earlyRaw
                if legEarlyLong {
                    lastAccLong = i; parentBarLong = i
                    parentHighLong = priorHigh[i]; parentLowLong = priorLow[i]; parentConfLong = false
                }
                if let pb = parentBarLong {
                    let age = i - pb
                    if age > confirmMaxAge {
                        parentBarLong = nil; parentHighLong = Double.nan; parentLowLong = Double.nan; parentConfLong = false
                    } else if !parentConfLong && age >= 0 && age <= confirmMaxAge && b.close > parentHighLong && confirmQuality {
                        legConfLong = true
                        legConfPHLong = parentHighLong
                        legConfPLLong = parentLowLong
                        parentConfLong = true
                    }
                }

                // Legacy Short
                if dataGap[i] {
                    lastAccShort = nil; prevEarlyShort = false; parentBarShort = nil
                    parentHighShort = Double.nan; parentLowShort = Double.nan; parentConfShort = false
                }
                let cdShort = lastAccShort == nil || (i - lastAccShort! >= cooldownBars)
                let legEarlyShort = earlyShortRaw && !prevEarlyShort && cdShort
                prevEarlyShort = earlyShortRaw
                if legEarlyShort {
                    lastAccShort = i; parentBarShort = i
                    parentHighShort = priorHigh[i]; parentLowShort = priorLow[i]; parentConfShort = false
                }
                if let pb = parentBarShort {
                    let age = i - pb
                    if age > confirmMaxAge {
                        parentBarShort = nil; parentHighShort = Double.nan; parentLowShort = Double.nan; parentConfShort = false
                    } else if !parentConfShort && age >= 0 && age <= confirmMaxAge && b.close < parentLowShort && confirmShortQuality {
                        legConfShort = true
                        legConfPHShort = parentHighShort
                        legConfPLShort = parentLowShort
                        parentConfShort = true
                    }
                }
            }

            // V6 Long Structural Gate
            var confLongNow = false
            if isConfirmed {
                let known = ready[i] && pricesValid[i] && atr[i].isFinite && atr[i] > 0 && imacd.md[i].isFinite && imacd.sb[i].isFinite && six.ropeHigh[i].isFinite && imacd.middle[i].isFinite
                if dataGap[i] || !known {
                    bodySupportLong = nil; legacyPHLong = Double.nan; legacyPLLong = Double.nan
                    structPendingLong = false; launchEvLong = false
                } else {
                    if b.close <= six.ropeHigh[i] {
                        bodySupportLong = nil
                    } else if min(b.open, b.close) > six.ropeHigh[i] {
                        bodySupportLong = i
                    }
                    if legConfLong && legConfPHLong.isFinite && legConfPLLong.isFinite && legConfPLLong <= legConfPHLong {
                        legacyPHLong = legConfPHLong
                        legacyPLLong = legConfPLLong
                        structPendingLong = true
                        launchEvLong = longSeedEv
                    } else if structPendingLong && longEvNow {
                        launchEvLong = true
                    }
                    if structPendingLong && (!legacyPHLong.isFinite || !legacyPLLong.isFinite || b.close < legacyPLLong) {
                        legacyPHLong = Double.nan; legacyPLLong = Double.nan
                        structPendingLong = false; launchEvLong = false
                    } else if structPendingLong && launchEvLong && bodySupportLong != nil
                                && legacyPHLong.isFinite && legacyPLLong.isFinite
                                && i > 0 && imacd.md[i - 1].isFinite
                                && b.close > six.ropeHigh[i] && b.close > legacyPHLong
                                && imacd.md[i] > imacd.sb[i] && imacd.md[i] > imacd.md[i - 1] {
                        confLongNow = true
                        structPendingLong = false
                        launchEvLong = false
                    }
                }
            }

            // V6 Short Structural Gate
            var confShortNow = false
            if isConfirmed {
                let known = ready[i] && pricesValid[i] && atr[i].isFinite && atr[i] > 0 && imacd.md[i].isFinite && imacd.sb[i].isFinite && six.ropeLow[i].isFinite && imacd.middle[i].isFinite
                if dataGap[i] || !known {
                    bodySupportShort = nil; legacyPHShort = Double.nan; legacyPLShort = Double.nan
                    structPendingShort = false; launchEvShort = false
                } else {
                    if b.close >= six.ropeLow[i] {
                        bodySupportShort = nil
                    } else if max(b.open, b.close) < six.ropeLow[i] {
                        bodySupportShort = i
                    }
                    if legConfShort && legConfPHShort.isFinite && legConfPLShort.isFinite && legConfPLShort <= legConfPHShort {
                        legacyPHShort = legConfPHShort
                        legacyPLShort = legConfPLShort
                        structPendingShort = true
                        launchEvShort = shortSeedEv
                    } else if structPendingShort && shortEvNow {
                        launchEvShort = true
                    }
                    if structPendingShort && b.close > legacyPHShort {
                        legacyPHShort = Double.nan; legacyPLShort = Double.nan
                        structPendingShort = false; launchEvShort = false
                    } else if structPendingShort && launchEvShort && bodySupportShort != nil
                                && legacyPHShort.isFinite && legacyPLShort.isFinite
                                && i > 0 && imacd.md[i - 1].isFinite
                                && b.close < six.ropeLow[i] && b.close < legacyPLShort
                                && imacd.md[i] < imacd.sb[i] && imacd.md[i] < imacd.md[i - 1] {
                        confShortNow = true
                        structPendingShort = false
                        launchEvShort = false
                    }
                }
            }

            let rawSide = confLongNow ? 1 : (confShortNow ? -1 : 0)
            rawSignalSide[i] = rawSide
            legacyPHOut[i] = legacyPHLong
            legacyPLOut[i] = legacyPLLong

            let rDist: Double = (rawSide == 1 && atr[i].isFinite && atr[i] > 0) ? (b.close - six.ropeHigh[i]) / atr[i]
                : (rawSide == -1 && atr[i].isFinite && atr[i] > 0) ? (six.ropeLow[i] - b.close) / atr[i]
                : Double.nan
            ropeDistArr[i] = rDist
            let v8Ok = !useOverheatFilter || (rDist.isFinite && rDist <= maxRopeDistanceAtr)
            v8AllowedArr[i] = v8Ok

            let volKnown = rv[i].isFinite && rv[i] >= 0
            let volOk = volKnown && rv[i] <= maxVolumeRatio
            let closeTimeSec = b.time + period.seconds
            let utcSun = SpikeIndicatorMath.isUtcSunday(epochSeconds: closeTimeSec)
            let calOk = !utcSun
            let v9BundleOk = baseAllowed && volOk && calOk
            v9BundleArr[i] = v9BundleOk

            let extra: (allowed: Bool, reason: String) = extraEntryFilter?(i, rawSide) ?? (allowed: true, reason: "")
            let v9EntryOk = bbEntryAllowed[i] && v8Ok && v9BundleOk && extra.allowed

            let rOut = SpikeIndicatorMath.burstRisk(
                side: rawSide, entry: b.close,
                extreme: rawSide == 1 ? recentLow[i] : recentHigh[i],
                atr: atr[i], floorAtr: riskFloor, bufferAtr: stopBuffer, tick: tick
            )
            let rf = rOut.valid ? (rOut.risk / b.close) : Double.nan
            let cr = rOut.valid && rf > 0 ? (roundTripCost / rf) : Double.nan
            sigRiskFrac[i] = rf
            sigCostR[i] = cr

            if isConfirmed && rawSide != 0 {
                var reasons = ""
                if !baseAssetKnown { reasons += "底层资产未知；" } else if !baseAllowed { reasons += "底层USDC；" }
                if !volKnown { reasons += "量比未知；" } else if !volOk { reasons += "量比>50；" }
                if utcSun { reasons += "UTC周日；" }
                if !bbEntryAllowed[i] { reasons += "BB条件未通过；" }
                if !v8Ok { reasons += "距六线>3ATR或未知；" }
                reasons += extra.reason
                lastV9Reasons = reasons.isEmpty ? "通过" : reasons
                lastV9Rv = rv[i]
                lastV9RiskFraction = rf
                lastV9CostR = cr
            }

            confirmedLong[i] = confLongNow && v9EntryOk
            confirmedShort[i] = confShortNow && v9EntryOk
        }

        return SpikeV9CoreResult(
            candles: candles, tick: tick, imacd: imacd, tr: tr, atr: atr, six: six,
            bbUpper: bbUpper, bbLower: bbLower, bbBasis: bbBasis,
            bbBandReady: bbBandReady, bbCompressed: bbCompressed, bbEntryAllowed: bbEntryAllowed,
            pricesValid: pricesValid, dataGap: dataGap, ready: ready, rv: rv,
            recentLow: recentLow, recentHigh: recentHigh,
            rawSignalSide: rawSignalSide, confirmedLong: confirmedLong, confirmedShort: confirmedShort,
            legacyParentHigh: legacyPHOut, legacyParentLow: legacyPLOut,
            baseAsset: baseAsset, v9BundleAllowed: v9BundleArr, v8EntryAllowed: v8AllowedArr,
            ropeDistanceAtr: ropeDistArr,
            lastV9Reasons: lastV9Reasons, lastV9Rv: lastV9Rv,
            lastV9RiskFraction: lastV9RiskFraction, lastV9CostR: lastV9CostR,
            signalReferenceRiskFraction: sigRiskFrac, signalReferenceCostR: sigCostR
        )
    }

    static func compute(
        symbol: String,
        candles: [Candle],
        period: CandlePeriod,
        settings: SpikeBurstV9Settings = .default,
        cutoffTime: Double? = nil,
        isLastBarLive: Bool = false
    ) -> SpikeBurstV9Snapshot {
        let filtered: [Candle] = {
            guard let cutoff = cutoffTime else { return candles }
            return candles.filter { $0.time < cutoff }
        }()
        let n = filtered.count
        guard let first = filtered.first, let last = filtered.last else { return .empty }
        let fp = "\(symbol)|\(n)|\(period.rawValue)|\(first.time)|\(last.time)|\(last.close)|\(last.high)|\(last.low)|\(isLastBarLive)|\(settings.fingerprint)"

        let core = evaluateCore(
            symbol: symbol, candles: filtered, period: period,
            useBbFilter: settings.useBbFilter, bbLength: settings.bbLength, bbMult: settings.bbMult,
            useOverheatFilter: settings.useOverheatFilter,
            isLastBarLive: isLastBarLive
        )

        // Reference state + RRBox display (1:1 `spike_burst_v9.pine`)
        let trailAtr = 4.0
        var trendSide = 0
        var entryBar: Int? = nil
        var entry = Double.nan
        var initialStop = Double.nan
        var risk = Double.nan
        var protection = Double.nan
        var peakR = 0.0
        var currentR = Double.nan
        var trailArmed = false

        var visProt = Array(repeating: Double.nan, count: n)
        var visProtArmed = Array(repeating: false, count: n)
        var visInit = Array(repeating: Double.nan, count: n)
        var visEntry = Array(repeating: Double.nan, count: n)
        var barColors = Array<UInt32?>(repeating: nil, count: n)
        var triangles: [SpikeV9SignalTriangle] = []
        var labels: [BurstChartLabel] = []
        var subMarkers: [BurstSubPaneMarker] = []

        // Mutable RR group builder
        struct ActiveRRState {
            let side: Int
            let startTime: Double
            let entry: Double
            let stop: Double
            let distance: Double
            var endTime: Double
            var maximum: Double
            var ended: Bool
            var exitPrice: Double?
            var exitGrossR: Double?
            var hit3R: Bool = false
            var hit5R: Bool = false
            var hit10R: Bool = false
            var milestoneTimes: [Double: Double] = [:] // level -> bar time when first hit
        }
        var rrStates: [ActiveRRState] = []
        var activeRRIdx: Int? = nil

        let confirmedEnd = isLastBarLive ? max(0, n - 1) : n

        for i in 0..<n {
            let b = filtered[i]
            let isConfirmed = (i < confirmedEnd)
            let sigSide = core.confirmedLong[i] ? 1 : (core.confirmedShort[i] ? -1 : 0)
            let rawSide = core.rawSignalSide[i]

            if trendSide != 0 {
                visProt[i] = protection
                visProtArmed[i] = trailArmed
                visInit[i] = initialStop
                visEntry[i] = entry
            }

            var referenceStarted = false
            var exitReference = false
            var referenceGap = false
            var exitSide = 0
            var exitPeakR = Double.nan
            var exitRefPrice = Double.nan
            var exitReason = ""

            if isConfirmed {
                if core.dataGap[i] && trendSide != 0 {
                    referenceGap = true
                    trendSide = 0
                    currentR = Double.nan
                    visProt[i] = Double.nan; visInit[i] = Double.nan; visEntry[i] = Double.nan
                }
                var endedThisBar = false
                if core.ready[i] && trendSide != 0, let eb = entryBar, i > eb {
                    let activeSide = trendSide
                    let p = SpikeIndicatorMath.burstPath(
                        side: trendSide, entry: entry, risk: risk,
                        priorProtection: protection, priorPeak: peakR, wasArmed: trailArmed,
                        open: b.open, high: b.high, low: b.low, close: b.close,
                        atr: core.atr[i], activationR: armR, distanceAtr: trailAtr, tick: core.tick
                    )
                    protection = p.protection; peakR = p.peakR; currentR = p.currentR; trailArmed = p.armed
                    if !p.alive {
                        exitReference = true; exitSide = activeSide
                        exitPeakR = peakR; exitRefPrice = p.exitPrice
                        exitReason = "保护触及"; endedThisBar = true; trendSide = 0
                        if settings.showExitLabels {
                            let sideTxt = activeSide == 1 ? "多头" : "空头"
                            labels.append(BurstChartLabel(
                                time: b.time, price: p.exitPrice,
                                text: "\(sideTxt)保护触及 · 参考结束\n\(PriceFormatter.format(p.exitPrice))",
                                anchor: activeSide == 1 ? .above : .below,
                                bgHex: 0x1E222D, bgOpacity: 0.88, textHex: 0xD1D4DC, small: true, bold: false
                            ))
                        }
                    }
                }
                let oppositeStopSignal = endedThisBar && exitSide != 0 && rawSide != exitSide
                if rawSide != 0 && (!endedThisBar || oppositeStopSignal) && rawSide != trendSide {
                    let rOut = SpikeIndicatorMath.burstRisk(
                        side: rawSide, entry: b.close,
                        extreme: rawSide == 1 ? core.recentLow[i] : core.recentHigh[i],
                        atr: core.atr[i], floorAtr: riskFloor, bufferAtr: stopBuffer, tick: core.tick
                    )
                    if trendSide != 0 {
                        exitReference = true; exitSide = trendSide
                        exitPeakR = peakR; exitRefPrice = b.close
                        exitReason = "反向确认"; trendSide = 0
                        if settings.showExitLabels {
                            let sideTxt = exitSide == 1 ? "多头" : "空头"
                            labels.append(BurstChartLabel(
                                time: b.time, price: b.close,
                                text: "\(sideTxt)反向确认 · 参考结束\n\(PriceFormatter.format(b.close))",
                                anchor: exitSide == 1 ? .above : .below,
                                bgHex: 0x1E222D, bgOpacity: 0.88, textHex: 0xD1D4DC, small: true, bold: false
                            ))
                        }
                    }
                    if sigSide != 0 && rOut.valid {
                        referenceStarted = true
                        trendSide = sigSide; entryBar = i; entry = b.close
                        initialStop = rOut.stop; risk = rOut.risk; protection = rOut.stop
                        peakR = 0.0; currentR = 0.0; trailArmed = false
                    }
                }

                // Confirmed display triangles, labels & sub-pane dots
                if sigSide != 0 {
                    triangles.append(SpikeV9SignalTriangle(
                        barIndex: i, time: b.time,
                        price: sigSide == 1 ? b.low : b.high,
                        isLong: sigSide == 1
                    ))
                    subMarkers.append(BurstSubPaneMarker(
                        barIndex: i, time: b.time, value: core.imacd.md[i],
                        isBullish: sigSide == 1, caption: nil
                    ))
                    if settings.showLabels {
                        let col = sigSide == 1 ? bullHex : bearHex
                        let off = (core.atr[i].isFinite ? core.atr[i] : 0) * 0.35
                        labels.append(BurstChartLabel(
                            time: b.time,
                            price: sigSide == 1 ? (b.low - off) : (b.high + off),
                            text: PriceFormatter.format(b.close),
                            anchor: sigSide == 1 ? .below : .above,
                            bgHex: col, bgOpacity: 0.14, textHex: col, small: true, bold: false
                        ))
                    }
                    barColors[i] = settings.signalColorHex
                }

                // RR Box lifecycle
                let rrCloseTime = b.time + period.seconds
                let rrRightTime = rrCloseTime + Double(settings.rrAhead) * period.seconds

                if referenceGap, let idx = activeRRIdx, idx < rrStates.count {
                    rrStates[idx].endTime = i > 0 ? (filtered[i - 1].time + period.seconds) : b.time
                    rrStates[idx].ended = true
                    activeRRIdx = nil
                }
                if let idx = activeRRIdx, idx < rrStates.count {
                    let ended = exitReference
                    let gPeak = ended ? exitPeakR : peakR
                    rrStates[idx].maximum = max(rrStates[idx].maximum, gPeak.isFinite ? gPeak : 0.0)
                    rrStates[idx].endTime = ended ? rrCloseTime : rrRightTime
                    if settings.showMilestones {
                        if rrStates[idx].maximum >= 3.0 && !rrStates[idx].hit3R {
                            rrStates[idx].hit3R = true; rrStates[idx].milestoneTimes[3.0] = b.time
                        }
                        if rrStates[idx].maximum >= 5.0 && !rrStates[idx].hit5R {
                            rrStates[idx].hit5R = true; rrStates[idx].milestoneTimes[5.0] = b.time
                        }
                        if rrStates[idx].maximum >= 10.0 && !rrStates[idx].hit10R {
                            rrStates[idx].hit10R = true; rrStates[idx].milestoneTimes[10.0] = b.time
                        }
                    }
                    if ended {
                        rrStates[idx].ended = true
                        if exitRefPrice.isFinite {
                            rrStates[idx].exitPrice = exitRefPrice
                            rrStates[idx].exitGrossR = Double(rrStates[idx].side) * (exitRefPrice - rrStates[idx].entry) / rrStates[idx].distance
                        }
                        activeRRIdx = nil
                    }
                }
                if referenceStarted {
                    let dist = Double(trendSide) * (entry - initialStop)
                    if entry.isFinite && initialStop.isFinite && entry > 0 && initialStop > 0 && dist > 0 {
                        while rrStates.count >= max(1, settings.rrKeep) {
                            rrStates.removeFirst()
                            if let a = activeRRIdx { activeRRIdx = a > 0 ? a - 1 : nil }
                        }
                        rrStates.append(ActiveRRState(
                            side: trendSide, startTime: b.time, entry: entry, stop: initialStop,
                            distance: dist, endTime: rrRightTime, maximum: 0.0, ended: false,
                            exitPrice: nil, exitGrossR: nil
                        ))
                        activeRRIdx = rrStates.count - 1
                    }
                }
            }
            _ = exitReason // retained for diagnostics parity
        }

        // Convert active & historical RR states into renderable groups
        var rrGroups: [BurstRRBoxGroup] = []
        if settings.showRisk && settings.rrShow {
            for (idx, st) in rrStates.enumerated() {
                let isLiveGroup = (idx == activeRRIdx && !st.ended)
                let extentR = max(3.0, st.maximum)
                let extent = st.entry + Double(st.side) * extentR * st.distance
                var tLines: [BurstGuideLine] = []
                var tLabels: [BurstChartLabel] = []
                var mLines: [BurstGuideLine] = []
                var mLabels: [BurstChartLabel] = []
                if settings.showMilestones {
                    for slot in 1...3 {
                        if slot == 3 && st.hit3R { continue }
                        let tp = st.entry + Double(st.side) * Double(slot) * st.distance
                        if tp > 0 {
                            tLines.append(BurstGuideLine(startTime: st.startTime, endTime: st.endTime, price: tp, colorHex: bullHex, opacity: 0.28, dashed: true, lineWidth: 1.0))
                            if isLiveGroup {
                                tLabels.append(BurstChartLabel(time: st.endTime, price: tp, text: "\(slot)R · \(PriceFormatter.format(tp))", anchor: .left, bgHex: nil, bgOpacity: 0, textHex: bullHex, small: true, bold: false))
                            }
                        }
                    }
                    for lvl in [3.0, 5.0, 10.0] {
                        if let hitT = st.milestoneTimes[lvl] {
                            let mp = st.entry + Double(st.side) * lvl * st.distance
                            if mp > 0 {
                                mLines.append(BurstGuideLine(startTime: st.startTime, endTime: st.endTime, price: mp, colorHex: bullHex, opacity: 0.65, dashed: true, lineWidth: 1.0))
                                mLabels.append(BurstChartLabel(time: hitT, price: mp, text: "\(Int(lvl))R 已达", anchor: .left, bgHex: bullHex, bgOpacity: 0.14, textHex: bullHex, small: true, bold: false))
                            }
                        }
                    }
                }
                let peakTagTxt: String = {
                    if settings.showMilestones && st.maximum < 3.0 { return "" }
                    return st.maximum >= 3.0
                        ? String(format: "峰值 %.2fR · %@", st.maximum, PriceFormatter.format(extent))
                        : "3R 观察位 · \(PriceFormatter.format(extent))"
                }()
                rrGroups.append(BurstRRBoxGroup(
                    side: st.side, startTime: st.startTime, endTime: st.endTime,
                    entry: st.entry, stop: st.stop, rewardExtent: extent, maxPeakR: st.maximum,
                    ended: st.ended, exitPrice: st.exitPrice, exitGrossR: st.exitGrossR, hidden: false,
                    targetLines: tLines, targetLabels: tLabels,
                    milestoneLines: mLines, milestoneLabels: mLabels,
                    entryTagText: PriceFormatter.format(st.entry),
                    stopTagText: "sl · \(PriceFormatter.format(st.stop))",
                    peakTagText: peakTagTxt
                ))
            }
        }

        // BB visibility masking
        var bbU = Array(repeating: Double.nan, count: n)
        var bbL = Array(repeating: Double.nan, count: n)
        var bbM = Array(repeating: Double.nan, count: n)
        for i in 0..<n {
            if core.bbBandReady[i] && (!settings.bbOnlyCompressed || core.bbCompressed[i]) {
                bbU[i] = core.bbUpper[i]
                bbL[i] = core.bbLower[i]
                if settings.bbShowBasis { bbM[i] = core.bbBasis[i] }
            }
        }

        var shownMd = core.imacd.md
        var shownSb = core.imacd.sb
        if isLastBarLive && n >= 2 {
            shownMd[n - 1] = core.imacd.md[n - 2]
            shownSb[n - 1] = core.imacd.sb[n - 2]
        }

        let stateText = trendSide == 1 ? "多头跟踪" : (trendSide == -1 ? "空头跟踪" : "当前无跟踪参考")
        let panelRows: [BurstPanelRow] = [
            BurstPanelRow(label: "SPIKE V9", value: stateText, tone: trendSide == 1 ? .bull : (trendSide == -1 ? .bear : .muted)),
            BurstPanelRow(label: "参考 / 峰值", value: currentR.isFinite ? String(format: "%.2fR / %.2fR", currentR, peakR) : "—", tone: .ink),
            BurstPanelRow(label: "资产类型 / 底层", value: "swap / \(core.baseAsset.isEmpty ? "未知" : core.baseAsset)", tone: .ink),
            BurstPanelRow(label: "最近原始确认", value: core.lastV9Reasons, tone: core.lastV9Reasons == "通过" ? .bull : .gold),
            BurstPanelRow(label: "确认量比", value: core.lastV9Rv.isFinite ? String(format: "%.2f", core.lastV9Rv) : "未知", tone: .ink),
            BurstPanelRow(label: "确认价参考风险", value: core.lastV9RiskFraction.isFinite ? String(format: "%.4f%%", core.lastV9RiskFraction * 100.0) : "—", tone: .ink),
            BurstPanelRow(label: "往返0.2%参考成本", value: core.lastV9CostR.isFinite ? String(format: "%.4fR", core.lastV9CostR) : "—", tone: .ink),
        ]

        return SpikeBurstV9Snapshot(
            fingerprint: fp,
            times: filtered.map(\.time),
            sixMA: BurstSixMASnapshot(s20: core.six.s20, e20: core.six.e20, s60: core.six.s60, e60: core.six.e60, s120: core.six.s120, e120: core.six.e120),
            bb: BurstBBChannelSnapshot(upper: bbU, lower: bbL, basis: bbM, compressed: core.bbCompressed),
            visibleProtection: visProt,
            visibleProtectionArmed: visProtArmed,
            visibleInitial: visInit,
            visibleEntry: visEntry,
            triangles: triangles,
            labels: labels,
            rrGroups: rrGroups,
            barColors: barColors,
            subPane: BurstSubPaneData(
                times: filtered.map(\.time),
                md: shownMd,
                sb: shownSb,
                quietZeroLine: Array(repeating: Double.nan, count: n),
                markers: subMarkers,
                panelRows: panelRows,
                secondaryPanelRows: [],
                hideOscillator: false
            )
        )
    }
}

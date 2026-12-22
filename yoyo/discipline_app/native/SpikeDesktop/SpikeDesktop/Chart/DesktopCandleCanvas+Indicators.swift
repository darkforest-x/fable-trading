import AppKit
import SwiftUI

enum V6MondayLevelProjection {
    static func lines(weeks: [V19WeekRange], cutoffTime: Double?, palette: TerminalPalette,
                      mondayWicks: [String: MondayWickTimes]) -> [ChartLineItem] {
        let cutoff = cutoffTime ?? .infinity
        let eligible = weeks.filter { $0.readyTime <= cutoff && min($0.expiresTime, cutoff) > $0.readyTime }
        let latestWeekKey = eligible.last?.weekKey
        var result: [ChartLineItem] = []
        for week in eligible {
            let end = min(week.expiresTime, cutoff)
            let wicks = mondayWicks[week.weekKey]
            ChartRangeStyle(palette: palette, cloudWidth: nil, latest: week.weekKey == latestWeekKey).append(
                to: &result,
                id: "v6-monday-\(week.weekKey)",
                high: week.high,
                low: week.low,
                upperPrice: week.upper1618,
                lowerPrice: week.lower1618,
                highTime: wicks?.high ?? week.readyTime,
                lowTime: wicks?.low ?? week.readyTime,
                ready: week.readyTime,
                end: end,
                bounds: true,
                extensions: true,
                tags: week.weekKey == latestWeekKey
            )
        }
        return result
    }
}

extension DesktopCandleCanvas {
    // MARK: - Grid, Zones, Cloud, Volume, MA

    func drawEmptyHint(ctx: inout GraphicsContext, size: CGSize) {
        let text = Text("正在载入 \(PriceFormatter.shortSymbol(symbol)) · \(activePeriod.label) K 线…")
            .font(chartAnnotationFont(13))
            .foregroundStyle(palette.canvasTextMuted)
        ctx.draw(text, at: CGPoint(x: size.width * 0.5, y: size.height * 0.5))
    }

    /// Computes cleanly aligned time-axis ticks across the ENTIRE visible plot (including future blank space to the right of the latest candle),
    /// anchored to natural calendar/clock boundaries so ticks glide smoothly without jumping during panning.
    func computeTimeTicks(mapper: ChartCoordinateMapper, metrics: ChartLayoutMetrics) -> [(index: Int, x: CGFloat, text: String, isMajor: Bool)] {
        guard !activeBars.isEmpty, activePeriod.seconds > 0 else { return [] }
        let minGap: CGFloat = 84
        let leftTime = mapper.time(atX: metrics.plotRect.minX)
        let rightTime = mapper.time(atX: metrics.plotRect.maxX)
        let visibleSpanSec = max(activePeriod.seconds, rightTime - leftTime)
        let minStepSec = max(activePeriod.seconds, Double(minGap / max(0.5, mapper.spacing)) * activePeriod.seconds)

        // Snap tick cadence to crisp TradingView-style human intervals (minutes -> hours -> whole days)
        let candidates: [Double] = [
            300, 600, 900, 1_800, 3_600, 7_200, 10_800, 14_400, 21_600, 43_200,
            86_400, 2 * 86_400, 3 * 86_400, 5 * 86_400, 7 * 86_400, 14 * 86_400, 30 * 86_400
        ]
        let stepSec = candidates.first(where: { $0 >= minStepSec }) ?? ceil(minStepSec / 86_400.0) * 86_400.0

        // Align tick phase to Asia/Shanghai (UTC+8) midnight so daily ticks land cleanly on 00:00 BJ
        let tzOffset: Double = 8 * 3600
        let firstTick = ceil((leftTime + tzOffset) / stepSec) * stepSec - tzOffset

        var ticks: [(index: Int, x: CGFloat, text: String, isMajor: Bool)] = []
        var lastX: CGFloat = -999
        var prevEpoch: Double? = nil
        var t = firstTick
        var safety = 0

        while t <= rightTime && safety < 48 {
            safety += 1
            let x = mapper.x(atTime: t)
            if x >= 32 && x <= metrics.plotRect.maxX - 32 && x - lastX >= minGap {
                let label = PriceFormatter.shanghaiAxisTick(
                    epochSeconds: t,
                    previousEpoch: prevEpoch,
                    visibleSpanSeconds: visibleSpanSec
                )
                ticks.append((safety, x, label.text, label.isMajor))
                lastX = x
                prevEpoch = t
            }
            t += stepSec
        }
        return ticks
    }

    func drawGrid(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper, metrics: ChartLayoutMetrics) {
        var gridPath = Path()
        let targetTicks = max(7, min(16, Int(metrics.plotRect.height / 42.0)))
        let ticks = ChartScaleCalculator.niceTicks(
            low: mapper.priceLow,
            high: mapper.priceHigh,
            targetCount: targetTicks,
            isLogScale: mapper.isLogScale
        )
        for price in ticks {
            let y = snapHalf(mapper.y(forPrice: price))
            guard y >= metrics.plotRect.minY && y <= metrics.plotRect.maxY else { continue }
            gridPath.move(to: CGPoint(x: metrics.plotRect.minX, y: y))
            gridPath.addLine(to: CGPoint(x: metrics.plotRect.maxX, y: y))
        }
        for tick in computeTimeTicks(mapper: mapper, metrics: metrics) {
            let x = snapHalf(tick.x)
            gridPath.move(to: CGPoint(x: x, y: metrics.plotRect.minY))
            gridPath.addLine(to: CGPoint(x: x, y: metrics.plotRect.maxY))
        }
        ctx.stroke(gridPath, with: .color(palette.gridLine), lineWidth: 1)
    }

    func drawMonthZones(ctx: inout GraphicsContext, zones: [MonthZoneSpan], mapper: ChartCoordinateMapper) {
        let plot = mapper.plot
        let shadeCol = Color(hex: indicatorSettings.monthFib.boundaryHex, opacity: isTrendlineFocusMode ? 0.04 : 0.08)
        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))
            for z in zones {
                let x1 = max(plot.minX, mapper.x(atTime: z.startTime))
                let x2 = min(plot.maxX, mapper.x(atTime: z.readyTime))
                guard x2 > x1 else { continue }
                let rect = CGRect(x: x1, y: plot.minY, width: x2 - x1, height: plot.height)
                layer.fill(Path(rect), with: .color(shadeCol))
            }
        }
    }

    /// 1:1 `spike_signal_cloud_v1_9.pine` silk-translucent EMA 20/50 cloud (honors custom user colors & opacity).
    func drawCloudBands(ctx: inout GraphicsContext, segments: [CloudBandSegment], mapper: ChartCoordinateMapper) {
        let plot = mapper.plot
        let cs = indicatorSettings.cloudV19
        let useThemeCloud = palette.usesPlaybookOceanStyle && cs.cloudBullHex == 0x2DB88F && cs.cloudBearHex == 0xD2647C
        let bullCol = useThemeCloud ? palette.cloudBull : Color(hex: cs.cloudBullHex, opacity: cs.cloudOpacity)
        let bearCol = useThemeCloud ? palette.cloudBear : Color(hex: cs.cloudBearHex, opacity: cs.cloudOpacity)
        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))
            for seg in segments where seg.points.count > 1 {
                var fillPath = Path()
                for (idx, pt) in seg.points.enumerated() {
                    let x = mapper.x(atTime: pt.time)
                    let yA = mapper.y(forPrice: pt.ema20)
                    if idx == 0 {
                        fillPath.move(to: CGPoint(x: x, y: yA))
                    } else {
                        fillPath.addLine(to: CGPoint(x: x, y: yA))
                    }
                }
                for pt in seg.points.reversed() {
                    fillPath.addLine(to: CGPoint(x: mapper.x(atTime: pt.time), y: mapper.y(forPrice: pt.ema50)))
                }
                fillPath.closeSubpath()
                layer.fill(fillPath, with: .color(seg.bullish ? bullCol : bearCol))
            }
        }
    }

    /// 1:1 `spike_signal_cloud_v1_9.pine` historical trade reference boxes (honors custom user colors, opacity,
    /// optional pre-confirmation darker shading switch & R labels).
    func drawV19TradePlans(ctx: inout GraphicsContext, plans: [V19TradePlan], mapper: ChartCoordinateMapper) {
        let plot = mapper.plot
        let visLeft = mapper.time(atX: plot.minX)
        let visRight = mapper.time(atX: plot.maxX)
        let cs = indicatorSettings.cloudV19
        let splitPreConfirm = cs.distinguishPreConfirmZone
        let profitCol = Color(hex: cs.profitFillHex, opacity: cs.planOpacity)
        let preConfirmCol: Color = {
            if palette.darkCanvas {
                return Color(hex: cs.profitFillHex, opacity: max(0.05, cs.planOpacity * 0.42))
            } else {
                // Darken RGB channels on light canvas so the pre-confirmation zone reads visibly darker, not paler.
                let r = Double((cs.profitFillHex >> 16) & 0xFF) / 255.0 * 0.42
                let g = Double((cs.profitFillHex >> 8) & 0xFF) / 255.0 * 0.42
                let b = Double(cs.profitFillHex & 0xFF) / 255.0 * 0.42
                return Color(red: r, green: g, blue: b, opacity: min(0.55, cs.planOpacity * 1.28))
            }
        }()
        let lossCol = Color(hex: cs.lossFillHex, opacity: min(0.60, cs.planOpacity + 0.03))

        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))
            for p in plans {
                let effectiveEnd = splitPreConfirm ? p.inclusiveDrawEndTime : p.drawEndTime
                guard effectiveEnd >= visLeft && p.confirmedTime <= visRight else { continue }
                let x1 = mapper.x(atTime: p.confirmedTime)
                let x2 = max(x1 + 2, mapper.x(atTime: effectiveEnd))
                let extent = max(p.plannedRR, p.peakR)
                let peakPrice = p.entry + Double(p.side) * p.peakR * p.risk
                let farPrice = p.entry + Double(p.side) * extent * p.risk

                if effectiveEnd > p.confirmedTime {
                    // Stop loss zone (red)
                    let yEntry = mapper.y(forPrice: p.entry)
                    let yStop = mapper.y(forPrice: p.stop)
                    let lossRect = CGRect(
                        x: x1, y: min(yEntry, yStop),
                        width: x2 - x1, height: max(1, abs(yStop - yEntry))
                    )
                    layer.fill(Path(lossRect), with: .color(lossCol))

                    // Reward / excursion zone (green; optionally split at confirmed close with darker pre-confirm shade)
                    let yFar = mapper.y(forPrice: farPrice)
                    if splitPreConfirm, let confClose = p.confirmClose {
                        let midPrice = p.side == 1
                            ? min(max(confClose, p.entry), farPrice)
                            : max(min(confClose, p.entry), farPrice)
                        let yMid = mapper.y(forPrice: midPrice)
                        let preH = abs(yMid - yEntry)
                        if preH >= 0.5 {
                            let preRect = CGRect(
                                x: x1, y: min(yEntry, yMid),
                                width: x2 - x1, height: preH
                            )
                            layer.fill(Path(preRect), with: .color(preConfirmCol))
                        }
                        let postH = abs(yFar - yMid)
                        if postH >= 0.5 {
                            let postRect = CGRect(
                                x: x1, y: min(yMid, yFar),
                                width: x2 - x1, height: postH
                            )
                            layer.fill(Path(postRect), with: .color(profitCol))
                        }
                    } else {
                        let profitRect = CGRect(
                            x: x1, y: min(yEntry, yFar),
                            width: x2 - x1, height: max(1, abs(yFar - yEntry))
                        )
                        layer.fill(Path(profitRect), with: .color(profitCol))
                    }

                    // Small crisp R markers (5R / 10R / peak R) when enabled and box is wide enough
                    if cs.showRLabels && (x2 - x1) >= 12 {
                        let minDist = p.risk * max(1.0, extent * 0.04)
                        var prevMark: Double? = nil
                        func drawRTick(price: Double, text: String) {
                            let y = snapHalf(mapper.y(forPrice: price))
                            guard y >= plot.minY + 8 && y <= plot.maxY - 8 else { return }
                            let tickStart = max(x1, x2 - max(6, mapper.spacing))
                            var tick = Path()
                            tick.move(to: CGPoint(x: tickStart, y: y))
                            tick.addLine(to: CGPoint(x: x2, y: y))
                            layer.stroke(tick, with: .color(palette.v19RInk), lineWidth: 1.0)
                            layer.draw(
                                Text(text).font(chartAnnotationFont(8.5, weight: .medium)).monospacedDigit().foregroundStyle(palette.v19RInk),
                                at: CGPoint(x: x2 - 2, y: y - 5.5),
                                anchor: .trailing
                            )
                        }
                        for rVal in [5.0, 10.0] where rVal <= extent {
                            let mp = p.entry + Double(p.side) * rVal * p.risk
                            let clearPeak = p.peakR <= 0 || abs(mp - peakPrice) > minDist
                            let clearPrior = prevMark.map { abs(mp - $0) > minDist } ?? true
                            if clearPeak && clearPrior {
                                drawRTick(price: mp, text: "\(Int(rVal))R")
                                prevMark = mp
                            }
                        }
                        if p.peakR >= 0.1 {
                            drawRTick(price: peakPrice, text: String(format: "%.1fR", p.peakR))
                        }
                    }
                }
            }
        }
    }

    /// 1:1 `spike_signal_cloud_v1_9.pine` current-timeframe Stoch(5,3,3) outside-1.618 ✓ / × glyphs.
    func drawV19FanshenMarkers(ctx: inout GraphicsContext, markers: [V19FanshenMarker], mapper: ChartCoordinateMapper) {
        let plot = mapper.plot
        let visLeft = mapper.time(atX: plot.minX) - activePeriod.seconds
        let visRight = mapper.time(atX: plot.maxX) + activePeriod.seconds
        let greenCheck = Color(hex: 0x26C447)
        let redCross = Color(hex: 0xFF5252)

        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))
            for m in markers {
                guard m.time >= visLeft && m.time <= visRight else { continue }
                let x = mapper.x(atTime: m.time)
                let y = m.bullish ? (mapper.y(forPrice: m.price) + 10) : (mapper.y(forPrice: m.price) - 10)
                guard y >= plot.minY + 6 && y <= plot.maxY - 6 else { continue }
                layer.draw(
                    Text(m.bullish ? "✓" : "×")
                        .font(chartPrimaryAnnotationFont(weight: .bold))
                        .foregroundStyle(m.bullish ? greenCheck : redCross),
                    at: CGPoint(x: x, y: y)
                )
            }
        }
    }

    func drawVolume(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper) {
        let curBars = activeBars
        guard let vis = mapper.visibleIndexRange() else { return }
        var maxVol = 0.0
        for i in vis { maxVol = max(maxVol, curBars[i].volume) }
        guard maxVol > 0 else { return }
        let maxHeight = mapper.plot.height * 0.11
        let barW = max(1.0, floor(mapper.spacing * 0.72))

        var upPath = Path()
        var dnPath = Path()
        for i in vis {
            let b = curBars[i]
            guard b.volume > 0 else { continue }
            let cx = floor(mapper.x(atTime: b.time))
            let h = max(1.0, floor(CGFloat(b.volume / maxVol) * maxHeight))
            let rect = CGRect(x: cx - floor(barW * 0.5), y: mapper.plot.maxY - h, width: barW, height: h)
            if b.isBullish { upPath.addRect(rect) } else { dnPath.addRect(rect) }
        }
        ctx.fill(upPath, with: .color(palette.candleBull.opacity(0.20)))
        ctx.fill(dnPath, with: .color(palette.candleBear.opacity(0.20)))
    }

    func drawAverages(ctx: inout GraphicsContext, averages: [IndicatorMASeries], mapper: ChartCoordinateMapper) {
        let curBars = activeBars
        guard let vis = mapper.visibleIndexRange() else { return }
        let start = max(0, vis.lowerBound - 1)
        let end = min(curBars.count - 1, vis.upperBound + 1)

        ctx.drawLayer { layer in
            layer.clip(to: Path(mapper.plot))
            for series in averages {
                var path = Path()
                var penDown = false
                for i in start...end {
                    guard i < series.values.count, let v = series.values[i], v.isFinite else {
                        penDown = false
                        continue
                    }
                    if i > start && abs((curBars[i].time - curBars[i - 1].time) - activePeriod.seconds) > 1e-3 {
                        penDown = false
                    }
                    let pt = CGPoint(x: mapper.x(atTime: curBars[i].time), y: mapper.y(forPrice: v))
                    if !penDown { path.move(to: pt); penDown = true }
                    else { path.addLine(to: pt) }
                }
                layer.stroke(path, with: .color(series.color), lineWidth: CGFloat(max(0.5, indicatorSettings.dualMA.lineWidth)))
            }
        }
    }

    // MARK: - Horizontal & Exact-Clipped 4H Trendline

    func drawHorizontalAndAuxiliaryLines(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper) -> [RayPriceTag] {
        var lines: [ChartLineItem] = []
        let cfg = config.wrappedValue
        let cutoff = replayCutoffTime
        let showMondayBounds = indicatorSettings.cloudV19.showMondayBounds
        let useCloud = replayPayload == nil && !isTrendlineFocusMode && cfg.showCloud && !cloudV19.weeks.isEmpty
        let cloudWidth = useCloud ? CGFloat(max(0.5, indicatorSettings.cloudV19.mondayLineWidth)) : nil
        if showsStructureRange {
            lines = StructureRangeOverlay.lines(
                ranges: structureRanges, left: mapper.time(atX: mapper.plot.minX),
                right: min(cutoff ?? .infinity, mapper.time(atX: mapper.plot.maxX)),
                settings: indicatorSettings.structureRange, palette: palette, cloudWidth: cloudWidth
            )
            if showsV6MondayOverlay {
                lines.append(contentsOf: V6MondayLevelProjection.lines(
                    weeks: cloudV19.weeks, cutoffTime: cutoff, palette: palette,
                    mondayWicks: cloudV19.mondayWicks
                ))
            }
        } else if let replay = replayPayload {
            if cfg.showsMondayLevels {
                lines.append(contentsOf: LevelProjection.mondayLines(
                    payload: nil,
                    historicalWeeks: replay.weeklyRanges ?? [],
                    showInternal: cfg.showInternalFib,
                    palette: palette,
                    cutoffTime: cutoff,
                    showBounds: showMondayBounds,
                    mondayWicks: cloudV19.mondayWicks
                ))
            }
        } else {
            if cfg.showsMonthLevels {
                let allMonths = mergedMonthRanges.isEmpty ? monthRanges : mergedMonthRanges
                let (mLines, _) = LevelProjection.monthLines(
                    ranges: allMonths,
                    palette: palette,
                    settings: indicatorSettings.monthFib,
                    cutoffTime: cutoff
                )
                lines.append(contentsOf: mLines)
            }
            if cfg.showsMondayLevels {
                // Mute noisy older historical weekly segments during trendline-event focus mode.
                if useCloud {
                    // 1:1 `spike_signal_cloud_v1_9.pine`: crisp NY Monday extrema & 1.618 across all loaded weeks
                    let latestWeekKey = cloudV19.weeks.last { week in
                        min(week.expiresTime, cutoff ?? .infinity) > week.readyTime
                    }?.weekKey
                    for w in cloudV19.weeks {
                        let exp = cutoff.map { min(w.expiresTime, $0) } ?? w.expiresTime
                        guard exp > w.readyTime else { continue }
                        let isLatest = (w.weekKey == latestWeekKey)
                        let wicks = cloudV19.mondayWicks[w.weekKey]
                        ChartRangeStyle(palette: palette, cloudWidth: cloudWidth, latest: isLatest).append(
                            to: &lines, id: "v19-\(w.weekKey)", high: w.high, low: w.low,
                            upperPrice: w.upper1618, lowerPrice: w.lower1618,
                            highTime: wicks?.high ?? w.readyTime, lowTime: wicks?.low ?? w.readyTime,
                            ready: w.readyTime, end: exp, bounds: showMondayBounds, extensions: true, tags: isLatest
                        )
                        if cfg.showInternalFib && isLatest {
                            let span = w.span
                            lines.append(ChartLineItem(id: "v19-\(w.weekKey)-u705", title: "上 0.705", price: w.low + 0.705 * span, color: palette.innerFibUpper.opacity(0.8), startTime: w.readyTime, endTime: exp, lineWidth: 0.9, dashed: true))
                            lines.append(ChartLineItem(id: "v19-\(w.weekKey)-u618", title: "上 0.618", price: w.low + 0.618 * span, color: palette.innerFibUpper.opacity(0.8), startTime: w.readyTime, endTime: exp, lineWidth: 0.9, dashed: true))
                            lines.append(ChartLineItem(id: "v19-\(w.weekKey)-mid", title: "EQ 0.5", price: w.low + 0.5 * span, color: palette.midpointLine, startTime: w.readyTime, endTime: exp, lineWidth: 0.9, dashed: true))
                            lines.append(ChartLineItem(id: "v19-\(w.weekKey)-l618", title: "下 0.618", price: w.high - 0.618 * span, color: palette.innerFibLower.opacity(0.8), startTime: w.readyTime, endTime: exp, lineWidth: 0.9, dashed: true))
                            lines.append(ChartLineItem(id: "v19-\(w.weekKey)-l705", title: "下 0.705", price: w.high - 0.705 * span, color: palette.innerFibLower.opacity(0.8), startTime: w.readyTime, endTime: exp, lineWidth: 0.9, dashed: true))
                        }
                    }
                } else {
                    let histWeeks = isTrendlineFocusMode ? [] : historicalMondays
                    lines.append(contentsOf: LevelProjection.mondayLines(
                        payload: mondayLevels,
                        historicalWeeks: histWeeks,
                        showInternal: cfg.showInternalFib,
                        palette: palette,
                        cutoffTime: cutoff,
                        showBounds: showMondayBounds,
                        mondayWicks: cloudV19.mondayWicks
                    ))
                }
            }
        }

        let plot = mapper.plot
        var priceTags: [RayPriceTag] = []
        var placedLabelYs: [CGFloat] = []
        let muteAlpha: Double = isTrendlineFocusMode ? 0.52 : 1.0
        let ink = RangeExtensionInk(lines: lines, enabled: unified1618)

        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))
            for item in lines {
                let rawP1 = CGPoint(
                    x: item.startTime.map { mapper.x(atTime: $0) } ?? plot.minX,
                    y: mapper.y(forPrice: item.price)
                )
                let rawP2 = CGPoint(
                    x: item.endTime.map { mapper.x(atTime: $0) } ?? plot.maxX,
                    y: item.endPrice.map { mapper.y(forPrice: $0) } ?? rawP1.y
                )
                guard let (c1, c2) = ChartLineClipper.clipSegment(rawP1, rawP2, to: plot) else { continue }
                let isHorizontal = (item.endPrice == nil)
                let colors = ink.colors(for: item)

                var p = Path()
                if isHorizontal {
                    let y = snapHalf(c1.y)
                    if let color = colors.axis, c2.x > c1.x, item.price > 0, item.price.isFinite {
                        priceTags.append(RayPriceTag(price: item.price, y: y, color: color))
                    }
                    p.move(to: CGPoint(x: c1.x, y: y))
                    p.addLine(to: CGPoint(x: c2.x, y: y))
                } else {
                    p.move(to: c1)
                    p.addLine(to: c2)
                }

                let col = colors.stroke.opacity(item.id.hasPrefix("p-") ? 1.0 : muteAlpha)
                let style: StrokeStyle = {
                    if let pat = item.dashPattern, !pat.isEmpty {
                        return StrokeStyle(lineWidth: item.lineWidth, dash: pat)
                    }
                    return item.dashed
                        ? StrokeStyle(lineWidth: item.lineWidth, dash: [4, 4])
                        : StrokeStyle(lineWidth: item.lineWidth)
                }()
                layer.stroke(p, with: .color(col), style: style)

                if item.showLabel && isHorizontal && !isTrendlineFocusMode
                    && c1.y >= plot.minY + 18 && c1.y <= plot.maxY - 18 && (c2.x - c1.x) > 105 {
                    let collides = placedLabelYs.contains { abs($0 - c1.y) < 18 }
                    if !collides {
                        placedLabelYs.append(c1.y)
                        let labelStr = "\(item.title) \(PriceFormatter.format(item.price))"
                        let labelFontSize = density.chartAnnotationFontSize
                        let estW = CGFloat(labelStr.count) * labelFontSize * 0.62 + 8
                        let rx = min(c2.x - 6, plot.maxX - 6)
                        let bg = CGRect(x: rx - estW, y: c1.y - labelFontSize - 4, width: estW, height: labelFontSize + 3)
                        layer.fill(Path(roundedRect: bg, cornerRadius: 2), with: .color(palette.canvasBg.opacity(0.84)))
                        let text = Text(labelStr)
                            .font(chartPrimaryAnnotationFont(weight: .medium, design: .monospaced))
                            .foregroundStyle(col)
                        layer.draw(text, at: CGPoint(x: rx - 4, y: c1.y - labelFontSize * 0.5 - 1.5), anchor: .trailing)
                    }
                }
            }
        }
        return priceTags
    }

    /// Exact parametric 4H trendline renderer:
    /// - Linear scale: Liang-Barsky clipped exact segment (never skews when `a_ms` scrolls off-screen).
    /// - Log scale: dense time-price sampling so every candle high matches the true linear trendline price.
    /// - Solid from anchor A through B to event candle (or latest candle); subtle dashed extension ahead.
    func drawBackendTrendline(ctx: inout GraphicsContext, seg: TrendlineSegment, mapper: ChartCoordinateMapper) {
        let t1 = seg.aMs / 1000.0
        let t2 = seg.bMs / 1000.0
        let span = t2 - t1
        guard span > 0, seg.aPrice > 0, seg.bPrice > 0 else { return }

        let slope = (seg.bPrice - seg.aPrice) / span
        let latestT = activeBars.last?.time ?? t2
        // Strict causal guard during Bar Replay: never draw trendlines ahead of the latest replayed bar.
        if let cutoff = replayCutoffTime, t2 > cutoff {
            return
        }
        let eventT = seg.eventCandleMs.map { $0 / 1000.0 }
        let rawSolidEnd = max(t2, eventT ?? latestT)
        let solidEndT = replayCutoffTime != nil ? min(rawSolidEnd, latestT) : rawSolidEnd
        let dashedEndT = replayCutoffTime != nil ? latestT : (max(solidEndT, latestT) + activePeriod.seconds * 2.0)

        func priceAt(_ t: Double) -> Double {
            seg.aPrice + slope * (t - t1)
        }

        let plot = mapper.plot
        let visLeftT = mapper.time(atX: plot.minX)
        let visRightT = mapper.time(atX: plot.maxX)

        func strokeTrendSpan(from sT: Double, to eT: Double, dashed: Bool, width: CGFloat, alpha: Double) {
            guard eT > sT else { return }
            let style = dashed
                ? StrokeStyle(lineWidth: width, lineCap: .round, dash: [5, 4])
                : StrokeStyle(lineWidth: width, lineCap: .round)

            if mapper.isLogScale {
                let loT = max(sT, visLeftT - activePeriod.seconds * 2)
                let hiT = min(eT, visRightT + activePeriod.seconds * 2)
                guard hiT > loT else { return }
                let steps = 48
                var path = Path()
                var started = false
                for i in 0...steps {
                    let t = loT + (hiT - loT) * Double(i) / Double(steps)
                    let pVal = priceAt(t)
                    guard pVal > 1e-12 else { continue }
                    let pt = CGPoint(x: mapper.x(atTime: t), y: mapper.y(forPrice: pVal))
                    if !started { path.move(to: pt); started = true }
                    else { path.addLine(to: pt) }
                }
                if started {
                    ctx.drawLayer { layer in
                        layer.clip(to: Path(plot))
                        layer.stroke(path, with: .color(palette.trendlineColor.opacity(alpha)), style: style)
                    }
                }
            } else {
                let p1 = CGPoint(x: mapper.x(atTime: sT), y: mapper.y(forPrice: priceAt(sT)))
                let p2 = CGPoint(x: mapper.x(atTime: eT), y: mapper.y(forPrice: priceAt(eT)))
                guard let (c1, c2) = ChartLineClipper.clipSegment(p1, p2, to: plot) else { return }
                var path = Path()
                path.move(to: c1)
                path.addLine(to: c2)
                ctx.drawLayer { layer in
                    layer.clip(to: Path(plot))
                    layer.stroke(path, with: .color(palette.trendlineColor.opacity(alpha)), style: style)
                }
            }
        }

        // 1:1 `spike_signal_cloud_v1_9.pine`: razor-crisp 1.05px trendline without bulky anchor circles
        let rightEdgeT = mapper.time(atX: plot.maxX)
        let extendedEndT = replayCutoffTime != nil ? solidEndT : max(dashedEndT, rightEdgeT)
        strokeTrendSpan(from: t1, to: extendedEndT, dashed: false, width: 1.05, alpha: 0.92)
    }

    /// 1:1 `spike_signal_cloud_v1_9.pine` `drawTrendSet`:
    /// - Historical broken / replaced 4H trendlines stay in their own region in faded tint (opacity 0.32, matching `color.new(ink, 68)`).
    /// - Active live 4H trendline extends cleanly rightward in full crisp brightness (#92DCE5 on dark / #2B2F36 on light).
    func drawV19Trendlines(ctx: inout GraphicsContext, recs: [V19TrendlineRec], mapper: ChartCoordinateMapper) {
        guard !recs.isEmpty else { return }
        let plot = mapper.plot
        let visLeftT = mapper.time(atX: plot.minX)
        let visRightT = mapper.time(atX: plot.maxX)
        let latestBarT = activeBars.last?.time ?? visRightT
        let cs = indicatorSettings.cloudV19
        let resInk = Color(hex: palette.darkCanvas ? cs.tlResistanceDarkHex : cs.tlResistanceLightHex)
        let supportInk = Color(hex: cs.tlSupportHex)
        let customWidth = CGFloat(max(0.5, cs.tlLineWidth))
        let histAlpha = max(0.08, min(0.95, cs.tlHistoryOpacity))

        func drawOne(_ r: V19TrendlineRec) {
            let sT = r.startTime
            let eT: Double
            if r.isLive {
                if let cutoff = replayCutoffTime {
                    eT = min(max(r.endTime, latestBarT), cutoff)
                } else {
                    eT = max(r.endTime, visRightT)
                }
            } else {
                eT = r.endTime
            }
            guard eT > sT, eT >= visLeftT, sT <= visRightT else { return }

            let baseColor = r.isSupport ? supportInk : resInk
            let alpha: Double = r.isLive
                ? (palette.darkCanvas ? 0.94 : 0.92)
                : histAlpha
            let width: CGFloat = r.isLive ? customWidth : max(0.5, customWidth - 0.1)
            let style = StrokeStyle(lineWidth: width, lineCap: .round)

            if mapper.isLogScale {
                let loT = max(sT, visLeftT - activePeriod.seconds * 2)
                let hiT = min(eT, visRightT + activePeriod.seconds * 2)
                guard hiT > loT else { return }
                let steps = 56
                var path = Path()
                var started = false
                for i in 0...steps {
                    let t = loT + (hiT - loT) * Double(i) / Double(steps)
                    let pVal = r.price(at: t)
                    guard pVal > 1e-12 else { continue }
                    let pt = CGPoint(x: mapper.x(atTime: t), y: mapper.y(forPrice: pVal))
                    if !started { path.move(to: pt); started = true }
                    else { path.addLine(to: pt) }
                }
                if started {
                    ctx.drawLayer { layer in
                        layer.clip(to: Path(plot))
                        layer.stroke(path, with: .color(baseColor.opacity(alpha)), style: style)
                    }
                }
            } else {
                let p1 = CGPoint(x: mapper.x(atTime: sT), y: mapper.y(forPrice: r.price(at: sT)))
                let p2 = CGPoint(x: mapper.x(atTime: eT), y: mapper.y(forPrice: r.price(at: eT)))
                guard let (c1, c2) = ChartLineClipper.clipSegment(p1, p2, to: plot) else { return }
                var path = Path()
                path.move(to: c1)
                path.addLine(to: c2)
                ctx.drawLayer { layer in
                    layer.clip(to: Path(plot))
                    layer.stroke(path, with: .color(baseColor.opacity(alpha)), style: style)
                }
            }
        }

        // Draw faded historical lines first, then the active live line on top
        for r in recs where !r.isLive { drawOne(r) }
        for r in recs where r.isLive { drawOne(r) }
    }

}

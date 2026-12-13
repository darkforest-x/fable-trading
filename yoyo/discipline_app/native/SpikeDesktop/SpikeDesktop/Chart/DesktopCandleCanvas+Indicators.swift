import AppKit
import SwiftUI

extension DesktopCandleCanvas {
    // MARK: - Grid, Zones, Cloud, Volume, MA

    func drawEmptyHint(ctx: inout GraphicsContext, size: CGSize) {
        let text = Text("正在载入 \(PriceFormatter.shortSymbol(symbol)) · \(activePeriod.label) K 线…")
            .font(.system(size: 13))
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
                                Text(text).font(.system(size: 8.5, weight: .medium)).monospacedDigit().foregroundStyle(palette.v19RInk),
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
                        .font(.system(size: 10.5, weight: .bold))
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

    // MARK: - Custom Pine Script Overlays

    func drawPineBackgrounds(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper) {
        let curBars = activeBars
        guard let vis = mapper.visibleIndexRange() else { return }
        let barW = max(1, mapper.spacing)
        ctx.drawLayer { layer in
            layer.clip(to: Path(mapper.plot))
            for res in pineResults where res.error == nil && res.bgColors.count == curBars.count {
                for i in vis {
                    guard let c = res.bgColors[i] else { continue }
                    let x = mapper.x(atTime: curBars[i].time) - barW * 0.5
                    let rect = CGRect(x: x, y: mapper.plot.minY, width: barW + 0.5, height: mapper.plot.height)
                    layer.fill(Path(rect), with: .color(c.swiftUIColor))
                }
            }
        }
    }

    func drawPineFills(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper) {
        let curBars = activeBars
        guard let vis = mapper.visibleIndexRange() else { return }
        let start = max(0, vis.lowerBound - 1)
        let end = min(curBars.count - 1, vis.upperBound + 1)

        ctx.drawLayer { layer in
            layer.clip(to: Path(mapper.plot))
            for res in pineResults where res.overlay && res.error == nil {
                for fill in res.fills {
                    guard fill.plotA < res.plots.count, fill.plotB < res.plots.count else { continue }
                    let va = res.plots[fill.plotA].values
                    let vb = res.plots[fill.plotB].values
                    guard va.count == curBars.count && vb.count == curBars.count else { continue }

                    var segPoints: [(x: CGFloat, yA: CGFloat, yB: CGFloat)] = []
                    var segColor: PineRGBA? = nil

                    func flush() {
                        guard segPoints.count >= 2, let col = segColor else {
                            segPoints.removeAll()
                            return
                        }
                        var path = Path()
                        path.move(to: CGPoint(x: segPoints[0].x, y: segPoints[0].yA))
                        for pt in segPoints.dropFirst() { path.addLine(to: CGPoint(x: pt.x, y: pt.yA)) }
                        for pt in segPoints.reversed() { path.addLine(to: CGPoint(x: pt.x, y: pt.yB)) }
                        path.closeSubpath()
                        layer.fill(path, with: .color(col.swiftUIColor))
                        segPoints.removeAll()
                    }

                    for i in start...end {
                        let a = va[i], b = vb[i]
                        let col = (i < fill.colors.count ? fill.colors[i] : nil) ?? fill.defaultColor
                        guard a.isFinite && b.isFinite else { flush(); segColor = nil; continue }
                        let pt = (x: mapper.x(atTime: curBars[i].time), yA: mapper.y(forPrice: a), yB: mapper.y(forPrice: b))
                        if let prevCol = segColor, prevCol != col {
                            segPoints.append(pt)
                            flush()
                            segPoints = [pt]
                            segColor = col
                        } else {
                            segColor = col
                            segPoints.append(pt)
                        }
                    }
                    flush()
                }
            }
        }
    }

    func drawPinePlotsAndHLines(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper) {
        let curBars = activeBars
        guard let vis = mapper.visibleIndexRange() else { return }
        let start = max(0, vis.lowerBound - 1)
        let end = min(curBars.count - 1, vis.upperBound + 1)

        ctx.drawLayer { layer in
            layer.clip(to: Path(mapper.plot))
            for res in pineResults where res.overlay && res.error == nil {
                for h in res.hlines {
                    let y = snapHalf(mapper.y(forPrice: h.price))
                    guard y >= mapper.plot.minY - 2 && y <= mapper.plot.maxY + 2 else { continue }
                    var line = Path()
                    line.move(to: CGPoint(x: mapper.plot.minX, y: y))
                    line.addLine(to: CGPoint(x: mapper.plot.maxX, y: y))
                    let style = h.dashed ? StrokeStyle(lineWidth: 1.0, dash: [5, 4]) : StrokeStyle(lineWidth: 1.0)
                    layer.stroke(line, with: .color(h.color.swiftUIColor), style: style)
                }

                for plot in res.plots where plot.values.count == curBars.count {
                    switch plot.style {
                    case .circles:
                        let r = max(2.0, plot.lineWidth * 1.1)
                        for i in start...end {
                            let v = plot.values[i]
                            guard v.isFinite else { continue }
                            let c = (i < plot.colors.count ? plot.colors[i] : nil) ?? plot.defaultColor
                            let cx = mapper.x(atTime: curBars[i].time)
                            let cy = mapper.y(forPrice: v)
                            layer.fill(Path(ellipseIn: CGRect(x: cx - r, y: cy - r, width: r * 2, height: r * 2)), with: .color(c.swiftUIColor))
                        }
                    case .line, .stepline, .histogram:
                        var path = Path()
                        var penDown = false
                        var currentColor: PineRGBA? = nil
                        var lastPt: CGPoint? = nil

                        func flushPath() {
                            if let c = currentColor, !path.isEmpty {
                                layer.stroke(path, with: .color(c.swiftUIColor), style: StrokeStyle(lineWidth: plot.lineWidth, lineCap: .round, lineJoin: .round))
                            }
                            path = Path()
                        }

                        for i in start...end {
                            let v = plot.values[i]
                            guard v.isFinite else {
                                flushPath()
                                penDown = false
                                lastPt = nil
                                continue
                            }
                            let c = (i < plot.colors.count ? plot.colors[i] : nil) ?? plot.defaultColor
                            let pt = CGPoint(x: mapper.x(atTime: curBars[i].time), y: mapper.y(forPrice: v))
                            if let prev = currentColor, prev != c, let lp = lastPt {
                                if plot.style == .stepline { path.addLine(to: CGPoint(x: pt.x, y: lp.y)) }
                                path.addLine(to: pt)
                                flushPath()
                                currentColor = c
                                path.move(to: pt)
                                penDown = true
                            } else if !penDown {
                                currentColor = c
                                path.move(to: pt)
                                penDown = true
                            } else {
                                if plot.style == .stepline, let lp = lastPt {
                                    path.addLine(to: CGPoint(x: pt.x, y: lp.y))
                                }
                                path.addLine(to: pt)
                            }
                            lastPt = pt
                        }
                        flushPath()
                    }
                }
            }
        }
    }

    func drawPineShapes(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper) {
        let curBars = activeBars
        guard let vis = mapper.visibleIndexRange() else { return }

        ctx.drawLayer { layer in
            layer.clip(to: Path(mapper.plot))
            for res in pineResults where res.overlay && res.error == nil {
                for s in res.shapes where s.flags.count == curBars.count {
                    let col = s.color.swiftUIColor
                    for i in vis where s.flags[i] {
                        let b = curBars[i]
                        let cx = mapper.x(atTime: b.time)
                        let baseY = s.location == .belowBar ? (mapper.y(forPrice: b.low) + 10) : (mapper.y(forPrice: b.high) - 10)
                        let sz: CGFloat = 4.5

                        switch s.shape {
                        case .triangleUp, .labelUp:
                            var tri = Path()
                            tri.move(to: CGPoint(x: cx, y: baseY - sz))
                            tri.addLine(to: CGPoint(x: cx - sz, y: baseY + sz))
                            tri.addLine(to: CGPoint(x: cx + sz, y: baseY + sz))
                            tri.closeSubpath()
                            layer.fill(tri, with: .color(col))
                        case .triangleDown, .labelDown:
                            var tri = Path()
                            tri.move(to: CGPoint(x: cx, y: baseY + sz))
                            tri.addLine(to: CGPoint(x: cx - sz, y: baseY - sz))
                            tri.addLine(to: CGPoint(x: cx + sz, y: baseY - sz))
                            tri.closeSubpath()
                            layer.fill(tri, with: .color(col))
                        case .circle:
                            layer.fill(Path(ellipseIn: CGRect(x: cx - 3.5, y: baseY - 3.5, width: 7, height: 7)), with: .color(col))
                        case .diamond:
                            var d = Path()
                            d.move(to: CGPoint(x: cx, y: baseY - sz))
                            d.addLine(to: CGPoint(x: cx + sz, y: baseY))
                            d.addLine(to: CGPoint(x: cx, y: baseY + sz))
                            d.addLine(to: CGPoint(x: cx - sz, y: baseY))
                            d.closeSubpath()
                            layer.fill(d, with: .color(col))
                        case .cross:
                            var p = Path()
                            p.move(to: CGPoint(x: cx - 3.5, y: baseY - 3.5)); p.addLine(to: CGPoint(x: cx + 3.5, y: baseY + 3.5))
                            p.move(to: CGPoint(x: cx - 3.5, y: baseY + 3.5)); p.addLine(to: CGPoint(x: cx + 3.5, y: baseY - 3.5))
                            layer.stroke(p, with: .color(col), lineWidth: 1.5)
                        }

                        if let txt = s.text, !txt.isEmpty {
                            let labelY = s.location == .belowBar ? (baseY + 12) : (baseY - 12)
                            layer.draw(
                                Text(txt).font(.system(size: 9.5, weight: .semibold)).foregroundStyle(col),
                                at: CGPoint(x: cx, y: labelY)
                            )
                        }
                    }
                }
            }
        }
    }

    func drawOrderSignalV3(ctx: inout GraphicsContext, snapshot: OrderSignalV3Snapshot, mapper: ChartCoordinateMapper) {
        let curBars = activeBars
        guard let vis = mapper.visibleIndexRange(), !curBars.isEmpty else { return }
        let visStartTime = curBars[vis.lowerBound].time
        let visEndTime = curBars[vis.upperBound].time

        ctx.drawLayer { layer in
            layer.clip(to: Path(mapper.plot))

            // 1) M12 Pivot(20,20) Support / Resistance dashed lines
            if !snapshot.srLines.isEmpty {
                var resPath = Path()
                var supPath = Path()
                for ln in snapshot.srLines {
                    if ln.endTime < visStartTime || ln.startTime > visEndTime { continue }
                    let y = snapHalf(mapper.y(forPrice: ln.price))
                    if y < mapper.plot.minY - 2 || y > mapper.plot.maxY + 2 { continue }
                    let x1 = max(mapper.plot.minX, mapper.x(atTime: ln.startTime))
                    let x2 = min(mapper.plot.maxX, mapper.x(atTime: ln.endTime))
                    if x2 <= x1 { continue }
                    if ln.isResistance {
                        resPath.move(to: CGPoint(x: x1, y: y))
                        resPath.addLine(to: CGPoint(x: x2, y: y))
                    } else {
                        supPath.move(to: CGPoint(x: x1, y: y))
                        supPath.addLine(to: CGPoint(x: x2, y: y))
                    }
                }
                let dash = StrokeStyle(lineWidth: 1.0, dash: [4, 3])
                if !resPath.isEmpty {
                    layer.stroke(resPath, with: .color(Color(hex: 0xF23645, opacity: 0.40)), style: dash)
                }
                if !supPath.isEmpty {
                    layer.stroke(supPath, with: .color(Color(hex: 0x089981, opacity: 0.40)), style: dash)
                }
            }

            // 2) 7 plotshape layers with per-bar vertical stacking so overlapping signals stay legible
            var bullStack: [Int: CGFloat] = [:]
            var bearStack: [Int: CGFloat] = [:]

            for m in snapshot.markers {
                guard m.barIndex >= vis.lowerBound && m.barIndex <= vis.upperBound, m.barIndex < curBars.count else { continue }
                let b = curBars[m.barIndex]
                let cx = mapper.x(atTime: b.time)
                let col = Color(hex: m.colorHex)
                let textCol = Color(hex: m.textColorHex)
                let triSize: CGFloat = {
                    switch m.size {
                    case .tiny: return 3.6
                    case .small: return 4.4
                    case .normal: return 5.2
                    case .large: return 6.2
                    }
                }()

                if m.isBullish {
                    let offset = bullStack[m.barIndex] ?? 0
                    let baseY = mapper.y(forPrice: b.low) + 10 + offset
                    switch m.style {
                    case .triangleUp:
                        var tri = Path()
                        tri.move(to: CGPoint(x: cx, y: baseY - triSize))
                        tri.addLine(to: CGPoint(x: cx - triSize, y: baseY + triSize))
                        tri.addLine(to: CGPoint(x: cx + triSize, y: baseY + triSize))
                        tri.closeSubpath()
                        layer.fill(tri, with: .color(col))
                        if let txt = m.text, !txt.isEmpty {
                            let resolved = layer.resolve(Text(txt).font(.system(size: m.size == .large ? 10 : 9, weight: .semibold)).foregroundStyle(col))
                            layer.draw(resolved, at: CGPoint(x: cx, y: baseY + triSize + 7))
                            bullStack[m.barIndex] = offset + triSize * 2 + 16
                        } else {
                            bullStack[m.barIndex] = offset + triSize * 2 + 4
                        }
                    case .labelUp:
                        let txt = m.text ?? "多"
                        let resolved = layer.resolve(Text(txt).font(.system(size: 10, weight: .semibold)).foregroundStyle(textCol))
                        let sz = resolved.measure(in: CGSize(width: 120, height: 24))
                        let padX: CGFloat = 6, padY: CGFloat = 3
                        let w = sz.width + padX * 2, h = sz.height + padY * 2
                        let tipY = baseY - 2
                        let rect = CGRect(x: cx - w * 0.5, y: tipY + 4, width: w, height: h)
                        var tip = Path()
                        tip.move(to: CGPoint(x: cx, y: tipY))
                        tip.addLine(to: CGPoint(x: cx - 4, y: tipY + 4.5))
                        tip.addLine(to: CGPoint(x: cx + 4, y: tipY + 4.5))
                        tip.closeSubpath()
                        layer.fill(tip, with: .color(col))
                        layer.fill(Path(roundedRect: rect, cornerRadius: 4), with: .color(col))
                        layer.draw(resolved, at: CGPoint(x: rect.midX, y: rect.midY))
                        bullStack[m.barIndex] = offset + h + 10
                    default:
                        break
                    }
                } else {
                    let offset = bearStack[m.barIndex] ?? 0
                    let baseY = mapper.y(forPrice: b.high) - 10 - offset
                    switch m.style {
                    case .triangleDown:
                        var tri = Path()
                        tri.move(to: CGPoint(x: cx, y: baseY + triSize))
                        tri.addLine(to: CGPoint(x: cx - triSize, y: baseY - triSize))
                        tri.addLine(to: CGPoint(x: cx + triSize, y: baseY - triSize))
                        tri.closeSubpath()
                        layer.fill(tri, with: .color(col))
                        if let txt = m.text, !txt.isEmpty {
                            let resolved = layer.resolve(Text(txt).font(.system(size: m.size == .large ? 10 : 9, weight: .semibold)).foregroundStyle(col))
                            layer.draw(resolved, at: CGPoint(x: cx, y: baseY - triSize - 7))
                            bearStack[m.barIndex] = offset + triSize * 2 + 16
                        } else {
                            bearStack[m.barIndex] = offset + triSize * 2 + 4
                        }
                    case .labelDown:
                        let txt = m.text ?? "空"
                        let resolved = layer.resolve(Text(txt).font(.system(size: 10, weight: .semibold)).foregroundStyle(textCol))
                        let sz = resolved.measure(in: CGSize(width: 120, height: 24))
                        let padX: CGFloat = 6, padY: CGFloat = 3
                        let w = sz.width + padX * 2, h = sz.height + padY * 2
                        let tipY = baseY + 2
                        let rect = CGRect(x: cx - w * 0.5, y: tipY - 4 - h, width: w, height: h)
                        var tip = Path()
                        tip.move(to: CGPoint(x: cx, y: tipY))
                        tip.addLine(to: CGPoint(x: cx - 4, y: tipY - 4.5))
                        tip.addLine(to: CGPoint(x: cx + 4, y: tipY - 4.5))
                        tip.closeSubpath()
                        layer.fill(tip, with: .color(col))
                        layer.fill(Path(roundedRect: rect, cornerRadius: 4), with: .color(col))
                        layer.draw(resolved, at: CGPoint(x: rect.midX, y: rect.midY))
                        bearStack[m.barIndex] = offset + h + 10
                    default:
                        break
                    }
                }
            }

            // 3) 🔥 Aggregated VWAP 18-line bubbles (`label.new` at low - 2.5*ATR / high + 2.5*ATR)
            for lbl in snapshot.aggLabels {
                guard lbl.barIndex >= vis.lowerBound && lbl.barIndex <= vis.upperBound else { continue }
                let cx = mapper.x(atTime: lbl.time)
                let anchorY = mapper.y(forPrice: lbl.price)
                let col = Color(hex: lbl.colorHex)
                let r1 = layer.resolve(Text(lbl.header).font(.system(size: 9.5, weight: .semibold)).foregroundStyle(Color.black))
                let r2 = layer.resolve(Text(lbl.rrText).font(.system(size: 9.0, weight: .medium)).monospacedDigit().foregroundStyle(Color.black))
                let s1 = r1.measure(in: CGSize(width: 180, height: 20))
                let s2 = r2.measure(in: CGSize(width: 180, height: 18))
                let padX: CGFloat = 7, padY: CGFloat = 4
                let w = max(s1.width, s2.width) + padX * 2
                let h = s1.height + s2.height + padY * 2 + 2
                let tipH: CGFloat = 5
                let rect = lbl.isBullish
                    ? CGRect(x: cx - w * 0.5, y: anchorY + tipH, width: w, height: h)
                    : CGRect(x: cx - w * 0.5, y: anchorY - tipH - h, width: w, height: h)
                var tip = Path()
                tip.move(to: CGPoint(x: cx, y: anchorY))
                if lbl.isBullish {
                    tip.addLine(to: CGPoint(x: cx - 4.5, y: anchorY + tipH + 0.5))
                    tip.addLine(to: CGPoint(x: cx + 4.5, y: anchorY + tipH + 0.5))
                } else {
                    tip.addLine(to: CGPoint(x: cx - 4.5, y: anchorY - tipH - 0.5))
                    tip.addLine(to: CGPoint(x: cx + 4.5, y: anchorY - tipH - 0.5))
                }
                tip.closeSubpath()
                layer.fill(tip, with: .color(col))
                layer.fill(Path(roundedRect: rect, cornerRadius: 4), with: .color(col))
                layer.draw(r1, at: CGPoint(x: rect.midX, y: rect.minY + padY + s1.height * 0.5))
                layer.draw(r2, at: CGPoint(x: rect.midX, y: rect.maxY - padY - s2.height * 0.5))
            }

            // 4) Right-side Osc momentum percentage pill (`label.style_label_left` at latest bar)
            if let osc = snapshot.oscBadge {
                let x = mapper.x(atTime: osc.time) + 8
                let y = mapper.y(forPrice: osc.price)
                if x < mapper.plot.maxX - 10 && y >= mapper.plot.minY && y <= mapper.plot.maxY {
                    let txt = String(format: "Osc: %.2f%%", osc.value)
                    let resolved = layer.resolve(Text(txt).font(.system(size: 10, weight: .semibold)).monospacedDigit().foregroundStyle(Color.white))
                    let sz = resolved.measure(in: CGSize(width: 120, height: 20))
                    let w = sz.width + 12, h = sz.height + 6
                    let col = Color(hex: osc.colorHex)
                    let rect = CGRect(x: min(x + 5, mapper.plot.maxX - w - 4), y: y - h * 0.5, width: w, height: h)
                    var tip = Path()
                    tip.move(to: CGPoint(x: rect.minX - 5, y: y))
                    tip.addLine(to: CGPoint(x: rect.minX + 0.5, y: y - 4))
                    tip.addLine(to: CGPoint(x: rect.minX + 0.5, y: y + 4))
                    tip.closeSubpath()
                    layer.fill(tip, with: .color(col))
                    layer.fill(Path(roundedRect: rect, cornerRadius: 4), with: .color(col))
                    layer.draw(resolved, at: CGPoint(x: rect.midX, y: rect.midY))
                }
            }
        }
    }


    // MARK: - Horizontal & Exact-Clipped 4H Trendline

    func drawHorizontalAndAuxiliaryLines(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper) {
        var lines: [ChartLineItem] = []
        let cfg = config.wrappedValue
        let cutoff = replayCutoffTime
        let showMondayBounds = indicatorSettings.cloudV19.showMondayBounds
        if let replay = replayPayload {
            if cfg.showMondayFib {
                lines.append(contentsOf: LevelProjection.mondayLines(
                    payload: nil,
                    historicalWeeks: replay.weeklyRanges ?? [],
                    showInternal: cfg.showInternalFib,
                    palette: palette,
                    cutoffTime: cutoff,
                    showBounds: showMondayBounds
                ))
            }
        } else {
            if cfg.showMonthFib {
                let allMonths = mergedMonthRanges.isEmpty ? monthRanges : mergedMonthRanges
                let (mLines, _) = LevelProjection.monthLines(
                    ranges: allMonths,
                    palette: palette,
                    settings: indicatorSettings.monthFib,
                    cutoffTime: cutoff
                )
                lines.append(contentsOf: mLines)
            }
            if cfg.showMondayFib {
                // Mute noisy older historical weekly segments during trendline-event focus mode.
                if !isTrendlineFocusMode && cfg.showCloud && !cloudV19.weeks.isEmpty {
                    // 1:1 `spike_signal_cloud_v1_9.pine`: crisp NY Monday extrema & 1.618 across all loaded weeks
                    let latestWeekKey = cloudV19.weeks.last?.weekKey
                    let monLW = CGFloat(max(0.5, indicatorSettings.cloudV19.mondayLineWidth))
                    for w in cloudV19.weeks {
                        let exp = cutoff.map { min(w.expiresTime, $0) } ?? w.expiresTime
                        guard exp > w.readyTime else { continue }
                        let isLatest = (w.weekKey == latestWeekKey)
                        lines.append(ChartLineItem(
                            id: "v19-\(w.weekKey)-u1618", title: "上 1.618", price: w.upper1618,
                            color: palette.v19FibLine.opacity(isLatest ? 0.92 : 0.72),
                            startTime: w.readyTime, endTime: exp, lineWidth: monLW, showLabel: false
                        ))
                        if showMondayBounds {
                            lines.append(ChartLineItem(
                                id: "v19-\(w.weekKey)-hi", title: "周一高", price: w.high,
                                color: palette.v19ExtremaLine.opacity(isLatest ? 0.9 : 0.65),
                                startTime: w.readyTime, endTime: exp, lineWidth: monLW, showLabel: false
                            ))
                            lines.append(ChartLineItem(
                                id: "v19-\(w.weekKey)-lo", title: "周一低", price: w.low,
                                color: palette.v19ExtremaLine.opacity(isLatest ? 0.9 : 0.65),
                                startTime: w.readyTime, endTime: exp, lineWidth: monLW, showLabel: false
                            ))
                        }
                        lines.append(ChartLineItem(
                            id: "v19-\(w.weekKey)-l1618", title: "下 1.618", price: w.lower1618,
                            color: palette.v19FibLine.opacity(isLatest ? 0.92 : 0.72),
                            startTime: w.readyTime, endTime: exp, lineWidth: monLW, showLabel: false
                        ))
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
                        showBounds: showMondayBounds
                    ))
                }
            }
        }

        let plot = mapper.plot
        var placedLabelYs: [CGFloat] = []
        let muteAlpha: Double = isTrendlineFocusMode ? 0.52 : 1.0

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

                var p = Path()
                if isHorizontal {
                    let y = snapHalf(c1.y)
                    p.move(to: CGPoint(x: c1.x, y: y))
                    p.addLine(to: CGPoint(x: c2.x, y: y))
                } else {
                    p.move(to: c1)
                    p.addLine(to: c2)
                }

                let col = item.color.opacity(item.id.hasPrefix("p-") ? 1.0 : muteAlpha)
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
                        let estW = CGFloat(labelStr.count) * 6.3 + 8
                        let rx = min(c2.x - 6, plot.maxX - 6)
                        let bg = CGRect(x: rx - estW, y: c1.y - 15, width: estW, height: 13)
                        layer.fill(Path(roundedRect: bg, cornerRadius: 2), with: .color(palette.canvasBg.opacity(0.84)))
                        let text = Text(labelStr)
                            .font(.system(size: 9.5, weight: .medium, design: .monospaced))
                            .foregroundStyle(col)
                        layer.draw(text, at: CGPoint(x: rx - 4, y: c1.y - 8.5), anchor: .trailing)
                    }
                }
            }
        }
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

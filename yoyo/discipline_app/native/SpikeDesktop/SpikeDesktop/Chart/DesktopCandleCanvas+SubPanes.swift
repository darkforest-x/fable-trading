import AppKit
import SwiftUI

extension DesktopCandleCanvas {

    // MARK: - Sub-Pane Y Coordinate Mapping

    struct SubPaneScale {
        let low: Double
        let high: Double
        let rect: CGRect

        func y(for value: Double) -> CGFloat {
            let span = max(1e-12, high - low)
            let norm = (value - low) / span
            return rect.maxY - CGFloat(norm) * rect.height
        }

        func value(forY y: CGFloat) -> Double {
            let norm = Double((rect.maxY - y) / max(1, rect.height))
            return low + norm * (high - low)
        }
    }

    func computeSubPaneScale(pane: ChartSubPaneLayout, vis: ClosedRange<Int>?) -> SubPaneScale {
        let insetRect = CGRect(
            x: pane.plotRect.minX,
            y: pane.plotRect.minY + 20,
            width: pane.plotRect.width,
            height: max(20, pane.plotRect.height - 28)
        )
        switch pane.kind {
        case .stochastic:
            return SubPaneScale(low: -4, high: 104, rect: insetRect)

        case .fanshenV1:
            var hi = 104.0
            if let vis, !fanshenV1.wvf.isEmpty {
                let loIdx = max(0, vis.lowerBound)
                let hiIdx = min(fanshenV1.wvf.count - 1, vis.upperBound)
                if loIdx <= hiIdx {
                    for i in loIdx...hiIdx {
                        if fanshenV1.wvf[i].isFinite { hi = max(hi, fanshenV1.wvf[i] * 1.08) }
                        if indicatorSettings.fanshenV1.showHighRange && fanshenV1.rangeHigh[i].isFinite {
                            hi = max(hi, fanshenV1.rangeHigh[i] * 1.08)
                        }
                        if indicatorSettings.fanshenV1.showStdDevLine && fanshenV1.upperBand[i].isFinite {
                            hi = max(hi, fanshenV1.upperBand[i] * 1.08)
                        }
                    }
                }
            }
            return SubPaneScale(low: -4, high: hi, rect: insetRect)

        case .spikeBurstV1, .spikeBurstV9, .spikeBurstV131:
            let data = burstSubPaneData(for: pane.kind)
            var mn = 0.0, mx = 0.0
            if let vis, !data.md.isEmpty {
                let loIdx = max(0, vis.lowerBound)
                let hiIdx = min(data.md.count - 1, vis.upperBound)
                if loIdx <= hiIdx {
                    for i in loIdx...hiIdx {
                        if data.md[i].isFinite { mn = min(mn, data.md[i]); mx = max(mx, data.md[i]) }
                        if i < data.sb.count && data.sb[i].isFinite { mn = min(mn, data.sb[i]); mx = max(mx, data.sb[i]) }
                    }
                }
            }
            let span = max(abs(mx - mn), max(abs(mx), abs(mn)) * 0.25)
            if span < 1e-12 {
                return SubPaneScale(low: -1.0, high: 1.0, rect: insetRect)
            }
            let pad = span * 0.14
            return SubPaneScale(low: mn - pad, high: mx + pad, rect: insetRect)

        case .weightedFunding:
            var mn = 0.0, mx = 0.0
            var hasFinite = false
            let asOf = fundingAsOf
            if let vis {
                for i in vis {
                    guard let v = fundingValue(for: pane.kind, at: i, asOf: asOf) else { continue }
                    mn = min(mn, v)
                    mx = max(mx, v)
                    hasFinite = true
                }
            }
            if !hasFinite {
                return SubPaneScale(low: -0.012, high: 0.012, rect: insetRect)
            }
            let maxAbs = max(0.005, max(abs(mn), abs(mx)))
            let lo = min(mn, -maxAbs * 0.25)
            let hi = max(mx, maxAbs * 0.25)
            let pad = max(0.001, (hi - lo) * 0.16)
            return SubPaneScale(low: lo - pad, high: hi + pad, rect: insetRect)
        }
    }

    func burstSubPaneData(for kind: ChartSubPaneKind) -> BurstSubPaneData {
        switch kind {
        case .spikeBurstV1: return spikeBurstV1.subPane
        case .spikeBurstV9: return spikeBurstV9.subPane
        case .spikeBurstV131: return spikeBurstV131.subPane
        default: return .empty
        }
    }

    // MARK: - Sub-Pane Canvas Drawing Pipeline

    func drawSubPanes(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper, metrics: ChartLayoutMetrics) {
        let vis = mapper.visibleIndexRange()
        let hiddenSet = config.wrappedValue.hiddenSubPanes

        for pane in metrics.subPanes {
            // Subtle backdrop & crisp 1px horizontal divider
            let divY = snapHalf(pane.dividerY)
            var divPath = Path()
            divPath.move(to: CGPoint(x: pane.plotRect.minX, y: divY))
            divPath.addLine(to: CGPoint(x: pane.axisRect.maxX, y: divY))
            ctx.stroke(divPath, with: .color(palette.canvasHairline), lineWidth: 1.0)

            // Right axis vertical divider continuation
            let axisX = snapHalf(pane.axisRect.minX)
            var axisSep = Path()
            axisSep.move(to: CGPoint(x: axisX, y: pane.plotRect.minY))
            axisSep.addLine(to: CGPoint(x: axisX, y: pane.plotRect.maxY))
            ctx.stroke(axisSep, with: .color(palette.canvasHairline), lineWidth: 1.0)

            if hiddenSet.contains(pane.kind) {
                continue
            }

            let scale = computeSubPaneScale(pane: pane, vis: vis)

            switch pane.kind {
            case .stochastic:
                drawStochasticSubPane(ctx: &ctx, pane: pane, scale: scale, vis: vis, mapper: mapper)
            case .fanshenV1:
                drawFanshenV1SubPane(ctx: &ctx, pane: pane, scale: scale, vis: vis, mapper: mapper)
            case .spikeBurstV1, .spikeBurstV9, .spikeBurstV131:
                let data = burstSubPaneData(for: pane.kind)
                let showPanel: Bool = {
                    switch pane.kind {
                    case .spikeBurstV1: return indicatorSettings.spikeBurstV1.showPanel
                    case .spikeBurstV9: return indicatorSettings.spikeBurstV9.showPanel
                    case .spikeBurstV131: return indicatorSettings.spikeBurstV131.showPanel && !indicatorSettings.spikeBurstV131.minimalMode
                    default: return false
                    }
                }()
                drawBurstSubPane(ctx: &ctx, pane: pane, data: data, showPanel: showPanel, scale: scale, vis: vis, mapper: mapper)
            case .weightedFunding:
                drawFundingSubPane(ctx: &ctx, pane: pane, scale: scale, vis: vis, mapper: mapper)
            }

            drawSubPaneRightAxis(ctx: &ctx, pane: pane, scale: scale)
        }
    }

    // MARK: - Funding histograms

    private var fundingAsOf: Double {
        if let replayCutoffTime { return replayCutoffTime }
        if replayPayload != nil, let last = activeBars.last { return last.time + activePeriod.seconds }
        return Date().timeIntervalSince1970
    }

    private func fundingValue(for kind: ChartSubPaneKind, at index: Int, asOf: Double) -> Double? {
        guard activeBars.indices.contains(index), kind == .weightedFunding else { return nil }
        return weightedFunding?.percent(open: activeBars[index].time, period: activePeriod, asOf: asOf,
                                        replaying: replayCutoffTime != nil || replayPayload != nil)
    }

    private func drawFundingSubPane(
        ctx: inout GraphicsContext,
        pane: ChartSubPaneLayout,
        scale: SubPaneScale,
        vis: ClosedRange<Int>?,
        mapper: ChartCoordinateMapper
    ) {
        let bullCol = Color(hex: palette.darkCanvas ? 0x77A9C7 : 0x3C769D)
        let bearCol = Color(hex: palette.darkCanvas ? 0x3B5970 : 0x8BA5B7)
        let asOf = fundingAsOf

        ctx.drawLayer { layer in
            layer.clip(to: Path(pane.plotRect))

            // 0% baseline
            let y0 = snapHalf(scale.y(for: 0))
            if y0 >= pane.plotRect.minY && y0 <= pane.plotRect.maxY {
                var zeroLine = Path()
                zeroLine.move(to: CGPoint(x: pane.plotRect.minX, y: y0))
                zeroLine.addLine(to: CGPoint(x: pane.plotRect.maxX, y: y0))
                layer.stroke(zeroLine, with: .color(palette.canvasTextMuted.opacity(0.45)), style: StrokeStyle(lineWidth: 0.9))
            }

            guard let vis, !activeBars.isEmpty else { return }
            let loIdx = max(0, vis.lowerBound)
            let hiIdx = min(activeBars.count - 1, vis.upperBound)
            guard loIdx <= hiIdx else { return }

            let barW = max(1.4, min(mapper.spacing * 0.72, 18.0))
            for i in loIdx...hiIdx {
                guard let v = fundingValue(for: pane.kind, at: i, asOf: asOf), v != 0 else { continue }
                let x = mapper.x(atTime: activeBars[i].time)
                let yv = scale.y(for: v)
                let top = min(y0, yv)
                let h = max(1.0, abs(yv - y0))
                let rect = CGRect(x: x - barW * 0.5, y: top, width: barW, height: h)
                let col = (v >= 0 ? bullCol : bearCol).opacity(0.90)
                layer.fill(Path(rect), with: .color(col))
            }
        }
    }

    // MARK: - 1. Standard Stochastic Sub-Pane

    private func drawStochasticSubPane(
        ctx: inout GraphicsContext,
        pane: ChartSubPaneLayout,
        scale: SubPaneScale,
        vis: ClosedRange<Int>?,
        mapper: ChartCoordinateMapper
    ) {
        let s = indicatorSettings.stochastic
        let plot = pane.plotRect
        let yUpper = snapHalf(scale.y(for: s.upperBand))
        let yMid = snapHalf(scale.y(for: (s.upperBand + s.lowerBand) * 0.5))
        let yLower = snapHalf(scale.y(for: s.lowerBand))

        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))

            // 20..80 translucent blue band
            let bandRect = CGRect(x: plot.minX, y: min(yUpper, yLower), width: plot.width, height: abs(yLower - yUpper))
            layer.fill(Path(bandRect), with: .color(Color(hex: s.bandFillHex, opacity: 0.10)))

            var bandLines = Path()
            bandLines.move(to: CGPoint(x: plot.minX, y: yUpper)); bandLines.addLine(to: CGPoint(x: plot.maxX, y: yUpper))
            bandLines.move(to: CGPoint(x: plot.minX, y: yLower)); bandLines.addLine(to: CGPoint(x: plot.maxX, y: yLower))
            layer.stroke(bandLines, with: .color(Color(hex: 0x787B86, opacity: 0.65)), style: StrokeStyle(lineWidth: 1.0, dash: [4, 4]))

            var midLine = Path()
            midLine.move(to: CGPoint(x: plot.minX, y: yMid)); midLine.addLine(to: CGPoint(x: plot.maxX, y: yMid))
            layer.stroke(midLine, with: .color(Color(hex: 0x787B86, opacity: 0.35)), style: StrokeStyle(lineWidth: 1.0, dash: [3, 4]))

            if let vis, !stochastic.isEmpty {
                let lw = CGFloat(max(0.8, s.lineWidth))
                strokeSubSeries(layer: &layer, times: stochastic.times, values: stochastic.k, vis: vis, mapper: mapper, scale: scale, color: Color(hex: s.kColorHex), lineWidth: lw)
                strokeSubSeries(layer: &layer, times: stochastic.times, values: stochastic.d, vis: vis, mapper: mapper, scale: scale, color: Color(hex: s.dColorHex), lineWidth: lw)
            }
        }
    }

    // MARK: - 2. 翻身版本 V1-2025-07-06 Sub-Pane

    private func drawFanshenV1SubPane(
        ctx: inout GraphicsContext,
        pane: ChartSubPaneLayout,
        scale: SubPaneScale,
        vis: ClosedRange<Int>?,
        mapper: ChartCoordinateMapper
    ) {
        let s = indicatorSettings.fanshenV1
        let plot = pane.plotRect
        let y80 = snapHalf(scale.y(for: 80))
        let y50 = snapHalf(scale.y(for: 50))
        let y20 = snapHalf(scale.y(for: 20))
        let y0 = scale.y(for: 0)

        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))

            let bandRect = CGRect(x: plot.minX, y: min(y80, y20), width: plot.width, height: abs(y20 - y80))
            layer.fill(Path(bandRect), with: .color(Color(hex: 0x2196F3, opacity: 0.10)))

            var hl = Path()
            hl.move(to: CGPoint(x: plot.minX, y: y80)); hl.addLine(to: CGPoint(x: plot.maxX, y: y80))
            hl.move(to: CGPoint(x: plot.minX, y: y20)); hl.addLine(to: CGPoint(x: plot.maxX, y: y20))
            layer.stroke(hl, with: .color(Color(hex: 0x787B86, opacity: 0.65)), style: StrokeStyle(lineWidth: 1.0, dash: [4, 4]))

            var mid = Path()
            mid.move(to: CGPoint(x: plot.minX, y: y50)); mid.addLine(to: CGPoint(x: plot.maxX, y: y50))
            layer.stroke(mid, with: .color(Color(hex: 0x787B86, opacity: 0.35)), style: StrokeStyle(lineWidth: 1.0, dash: [3, 4]))

            if let vis, !fanshenV1.isEmpty {
                let start = max(0, vis.lowerBound)
                let end = min(fanshenV1.times.count - 1, vis.upperBound)
                if start <= end {
                    // Williams Vix Fix histogram bars
                    let barW = max(1.5, min(6.0, floor(mapper.spacing * 0.56)))
                    var limePath = Path()
                    var grayPath = Path()
                    for i in start...end {
                        let w = fanshenV1.wvf[i]
                        guard w.isFinite && w >= 0 else { continue }
                        let cx = floor(mapper.x(atTime: fanshenV1.times[i]))
                        let yTop = scale.y(for: w)
                        let rect = CGRect(x: cx - floor(barW * 0.5), y: min(yTop, y0), width: barW, height: max(1.0, abs(y0 - yTop)))
                        if i < fanshenV1.wvfGreen.count && fanshenV1.wvfGreen[i] {
                            limePath.addRect(rect)
                        } else {
                            grayPath.addRect(rect)
                        }
                    }
                    if !grayPath.isEmpty { layer.fill(grayPath, with: .color(Color(hex: s.wvfGrayHex, opacity: 0.70))) }
                    if !limePath.isEmpty { layer.fill(limePath, with: .color(Color(hex: s.wvfLimeHex, opacity: 0.90))) }

                    // Optional WVF high range & std dev lines
                    if s.showHighRange {
                        strokeSubSeries(layer: &layer, times: fanshenV1.times, values: fanshenV1.rangeHigh, vis: vis, mapper: mapper, scale: scale, color: Color.orange, lineWidth: 1.6)
                        strokeSubSeries(layer: &layer, times: fanshenV1.times, values: fanshenV1.rangeLow, vis: vis, mapper: mapper, scale: scale, color: Color.orange, lineWidth: 1.6)
                    }
                    if s.showStdDevLine {
                        strokeSubSeries(layer: &layer, times: fanshenV1.times, values: fanshenV1.upperBand, vis: vis, mapper: mapper, scale: scale, color: Color.cyan, lineWidth: 1.5)
                    }

                    // %K and %D curves
                    strokeSubSeries(layer: &layer, times: fanshenV1.times, values: fanshenV1.k, vis: vis, mapper: mapper, scale: scale, color: Color(hex: s.kColorHex), lineWidth: 1.4)
                    strokeSubSeries(layer: &layer, times: fanshenV1.times, values: fanshenV1.d, vis: vis, mapper: mapper, scale: scale, color: Color(hex: s.dColorHex), lineWidth: 1.4)

                    // Oversold long green triangles at bottom & overbought short red triangles at top
                    let triSz: CGFloat = 4.2
                    let longCol = Color(hex: 0x39F340)
                    let shortCol = Color(hex: 0xFF5252)
                    for sig in fanshenV1.signals where sig.barIndex >= start && sig.barIndex <= end {
                        let cx = mapper.x(atTime: sig.time)
                        var p = Path()
                        if sig.isLong {
                            let cy = plot.maxY - 7
                            p.move(to: CGPoint(x: cx, y: cy - triSz))
                            p.addLine(to: CGPoint(x: cx - triSz, y: cy + triSz))
                            p.addLine(to: CGPoint(x: cx + triSz, y: cy + triSz))
                            p.closeSubpath()
                            layer.fill(p, with: .color(longCol))
                        } else {
                            let cy = plot.minY + 19
                            p.move(to: CGPoint(x: cx, y: cy + triSz))
                            p.addLine(to: CGPoint(x: cx - triSz, y: cy - triSz))
                            p.addLine(to: CGPoint(x: cx + triSz, y: cy - triSz))
                            p.closeSubpath()
                            layer.fill(p, with: .color(shortCol))
                        }
                    }
                }
            }
        }
    }

    // MARK: - 3. SPIKE Burst V1 / V9 / V13.1 IMACD Sub-Pane + Status Panel

    private func drawBurstSubPane(
        ctx: inout GraphicsContext,
        pane: ChartSubPaneLayout,
        data: BurstSubPaneData,
        showPanel: Bool,
        scale: SubPaneScale,
        vis: ClosedRange<Int>?,
        mapper: ChartCoordinateMapper
    ) {
        let plot = pane.plotRect
        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))

            if !data.hideOscillator {
                // Solid zero axis
                let y0 = snapHalf(scale.y(for: 0))
                if y0 >= plot.minY && y0 <= plot.maxY {
                    var zero = Path()
                    zero.move(to: CGPoint(x: plot.minX, y: y0))
                    zero.addLine(to: CGPoint(x: plot.maxX, y: y0))
                    layer.stroke(zero, with: .color(palette.canvasTextPrimary.opacity(0.32)), lineWidth: 1.0)
                }

                if let vis, !data.times.isEmpty {
                    // V1 qualified quiet gold band on zero axis
                    if data.quietZeroLine.count == data.times.count {
                        strokeSubSeries(layer: &layer, times: data.times, values: data.quietZeroLine, vis: vis, mapper: mapper, scale: scale, color: Color(hex: SpikeBurstV1Engine.goldHex, opacity: 0.90), lineWidth: 3.0)
                    }
                    // IMACD main line & signal line
                    strokeSubSeries(layer: &layer, times: data.times, values: data.md, vis: vis, mapper: mapper, scale: scale, color: Color(hex: 0x4679C9), lineWidth: 1.8)
                    strokeSubSeries(layer: &layer, times: data.times, values: data.sb, vis: vis, mapper: mapper, scale: scale, color: Color(hex: 0xCB882A), lineWidth: 1.6)

                    // Confirmation / burst dots & optional captions
                    let bullCol = Color(hex: SpikeBurstV1Engine.bullHex)
                    let bearCol = Color(hex: SpikeBurstV1Engine.bearHex)
                    for m in data.markers where m.barIndex >= vis.lowerBound && m.barIndex <= vis.upperBound && m.value.isFinite {
                        let cx = mapper.x(atTime: m.time)
                        let cy = scale.y(for: m.value)
                        let col = m.isBullish ? bullCol : bearCol
                        layer.fill(Path(ellipseIn: CGRect(x: cx - 3.6, y: cy - 3.6, width: 7.2, height: 7.2)), with: .color(col))
                        if let cap = m.caption {
                            let ty = m.isBullish ? max(plot.minY + 14, cy - 11) : min(plot.maxY - 10, cy + 11)
                            layer.draw(Text(cap).font(chartAnnotationFont(9, weight: .semibold)).foregroundStyle(col), at: CGPoint(x: cx, y: ty))
                        }
                    }
                }
            }

            // Compact top-right status panel inside sub-pane (1:1 Pine `table.new(position.top_right, ...)`)
            if showPanel && !data.panelRows.isEmpty && plot.width >= 320 && plot.height >= 72 {
                drawSubPaneStatusTable(layer: &layer, rows: data.panelRows, in: plot, alignBottomCenter: false)
            }
            if showPanel && !data.secondaryPanelRows.isEmpty && plot.width >= 480 && plot.height >= 100 {
                drawSubPaneStatusTable(layer: &layer, rows: data.secondaryPanelRows, in: plot, alignBottomCenter: true)
            }
        }
    }

    private func drawSubPaneStatusTable(
        layer: inout GraphicsContext,
        rows: [BurstPanelRow],
        in plot: CGRect,
        alignBottomCenter: Bool
    ) {
        let maxVisibleRows = max(2, min(rows.count, Int((plot.height - 14) / 14.5)))
        let slice = Array(rows.prefix(maxVisibleRows))
        let rowH: CGFloat = 14.0
        let padX: CGFloat = 7
        let padY: CGFloat = 4
        let tableW: CGFloat = min(296, plot.width * 0.42)
        let tableH = CGFloat(slice.count) * rowH + padY * 2
        let ox = alignBottomCenter ? (plot.midX - tableW * 0.5) : (plot.maxX - tableW - 8)
        let oy = alignBottomCenter ? (plot.maxY - tableH - 4) : (plot.minY + 6)
        let rect = CGRect(x: ox, y: oy, width: tableW, height: tableH)

        layer.fill(Path(roundedRect: rect, cornerRadius: 5), with: .color(palette.canvasBg.opacity(0.86)))
        layer.stroke(Path(roundedRect: rect, cornerRadius: 5), with: .color(palette.canvasHairline.opacity(0.85)), lineWidth: 0.8)

        for (idx, row) in slice.enumerated() {
            let cy = oy + padY + CGFloat(idx) * rowH + rowH * 0.5
            let valCol: Color = {
                switch row.tone {
                case .bull: return Color(hex: SpikeBurstV1Engine.bullHex)
                case .bear: return Color(hex: SpikeBurstV1Engine.bearHex)
                case .gold: return Color(hex: SpikeBurstV1Engine.goldHex)
                case .blue: return Color(hex: SpikeBurstV1Engine.blueHex)
                case .htf: return Color(hex: 0x9DB7FF)
                case .ink: return palette.canvasTextPrimary
                case .muted: return palette.canvasTextMuted
                case .custom(let hex): return Color(hex: hex)
                }
            }()
            layer.draw(
                Text(row.label).font(chartAnnotationFont(idx == 0 ? 9.5 : 8.5, weight: idx == 0 ? .semibold : .regular)).foregroundStyle(idx == 0 ? palette.canvasTextPrimary : palette.canvasTextMuted),
                at: CGPoint(x: ox + padX, y: cy),
                anchor: .leading
            )
            let clippedVal = row.value.count > 26 ? String(row.value.prefix(25)) + "…" : row.value
            layer.draw(
                Text(clippedVal).font(chartAnnotationFont(idx == 0 ? 9.5 : 8.5, weight: idx == 0 ? .semibold : .medium)).monospacedDigit().foregroundStyle(valCol),
                at: CGPoint(x: ox + tableW - padX, y: cy),
                anchor: .trailing
            )
        }
    }

    // MARK: - Sub-Pane Right Axis & Hover Crosshair

    private func drawSubPaneRightAxis(ctx: inout GraphicsContext, pane: ChartSubPaneLayout, scale: SubPaneScale) {
        let axisX = pane.axisRect.minX + 8
        let ticks: [Double]
        switch pane.kind {
        case .stochastic, .fanshenV1:
            ticks = scale.high > 110 ? [0, 20, 50, 80, floor(scale.high / 20) * 20] : [20, 50, 80]
        case .spikeBurstV1, .spikeBurstV9, .spikeBurstV131:
            ticks = ChartScaleCalculator.niceTicks(low: scale.low, high: scale.high, targetCount: max(3, min(5, Int(pane.plotRect.height / 32.0))), isLogScale: false)
        case .weightedFunding:
            var t = ChartScaleCalculator.niceTicks(low: scale.low, high: scale.high, targetCount: max(3, min(5, Int(pane.plotRect.height / 34.0))), isLogScale: false)
            if !t.contains(where: { abs($0) < 1e-9 }) { t.append(0) }
            ticks = t.sorted()
        }

        let weighted = pane.kind == .weightedFunding
        let cursorY = controller.hoverPoint.flatMap { position -> CGFloat? in
            guard weighted, pane.plotRect.contains(position) else { return nil }
            return min(max(position.y, pane.plotRect.minY + 11), pane.plotRect.maxY - 11)
        }
        let latest: Double? = {
            guard weighted, let rate = fundingValue(for: pane.kind, at: activeBars.count - 1, asOf: fundingAsOf),
                  (scale.low...scale.high).contains(rate) else { return nil }
            if let cursorY, abs(cursorY - scale.y(for: rate)) < 21 { return nil }
            return rate
        }()
        for val in ticks {
            let y = scale.y(for: val)
            if let cursorY, abs(y - cursorY) < 17 { continue }
            if let latest, abs(y - scale.y(for: latest)) < 17 { continue }
            guard y >= pane.plotRect.minY + 8 && y <= pane.plotRect.maxY - 8 else { continue }
            let txt = formatSubAxisValue(val, kind: pane.kind)
            ctx.draw(
                Text(txt).font(chartAnnotationFont(10.5, weight: .regular)).monospacedDigit().foregroundStyle(palette.canvasTextSecondary),
                at: CGPoint(x: axisX, y: y),
                anchor: .leading
            )
        }

        // Never present an older weighted sample as the current rate when the current hour is missing.
        if let latest {
            drawWeightedBadge(ctx: &ctx, value: latest, y: scale.y(for: latest), pane: pane, crosshair: false)
        }
    }

    private func drawWeightedBadge(ctx: inout GraphicsContext, value: Double, y: CGFloat,
                                   pane: ChartSubPaneLayout, crosshair: Bool) {
        let label = Text(String(format: "%.6f%%", value))
            .font(.system(size: 10, weight: .semibold)).monospacedDigit()
            .foregroundStyle(crosshair ? palette.crosshairBadgeFg : .white)
        let text = ctx.resolve(label)
        let width = max(pane.axisRect.width - 4, ceil(text.measure(in: .init(width: 200, height: 20)).width) + 10)
        let center = min(max(y, pane.plotRect.minY + 11), pane.plotRect.maxY - 11)
        let rect = CGRect(x: pane.axisRect.maxX - width - 4, y: center - 9.5, width: width, height: 19)
        let color = crosshair ? palette.crosshairBadgeBg : Color(hex: value >= 0 ? 0x487593 : 0x354F63)
        ctx.fill(tvAxisTagPath(in: rect), with: .color(color))
        ctx.draw(text, at: CGPoint(x: rect.midX, y: center), anchor: .center)
    }

    func drawSubPaneCrosshairOverlay(ctx: inout GraphicsContext, hover: CGPoint, metrics: ChartLayoutMetrics, mapper: ChartCoordinateMapper) {
        guard let pane = metrics.subPane(containing: hover),
              !config.wrappedValue.hiddenSubPanes.contains(pane.kind) else { return }
        let vis = mapper.visibleIndexRange()
        let scale = computeSubPaneScale(pane: pane, vis: vis)
        let cy = snapHalf(hover.y)

        var hLine = Path()
        hLine.move(to: CGPoint(x: pane.plotRect.minX, y: cy))
        hLine.addLine(to: CGPoint(x: pane.plotRect.maxX, y: cy))
        ctx.stroke(hLine, with: .color(palette.canvasTextSecondary.opacity(0.55)), style: StrokeStyle(lineWidth: 1, dash: [4, 4]))

        let v = scale.value(forY: hover.y)
        if pane.kind == .weightedFunding {
            drawWeightedBadge(ctx: &ctx, value: v, y: cy, pane: pane, crosshair: true)
            return
        }
        let vStr = formatSubAxisValue(v, kind: pane.kind)
        let pRect = CGRect(x: pane.axisRect.minX, y: min(max(cy - 10, pane.plotRect.minY + 1), pane.plotRect.maxY - 21), width: ChartLayoutMetrics.rightAxisWidth - 5, height: 20)
        ctx.fill(tvAxisTagPath(in: pRect), with: .color(palette.crosshairBadgeBg))
        ctx.draw(
            Text(vStr).font(chartAnnotationFont(10.5, weight: .regular)).monospacedDigit().foregroundStyle(palette.crosshairBadgeFg),
            at: CGPoint(x: pane.axisRect.minX + 8, y: pRect.midY),
            anchor: .leading
        )
    }

    private func formatSubAxisValue(_ v: Double, kind: ChartSubPaneKind) -> String {
        switch kind {
        case .stochastic, .fanshenV1:
            return String(format: "%.1f", v)
        case .spikeBurstV1, .spikeBurstV9, .spikeBurstV131:
            let a = abs(v)
            if a < 1e-12 { return "0" }
            if a >= 100 { return String(format: "%.1f", v) }
            if a >= 1 { return String(format: "%.2f", v) }
            if a >= 0.01 { return String(format: "%.4f", v) }
            return String(format: "%.5f", v)
        case .weightedFunding:
            let digits = abs(v * 100 - (v * 100).rounded()) < 1e-7 ? 2 : 4
            return String(format: "%.*f%%", digits, abs(v) < 1e-9 ? 0.0 : v)
        }
    }

    private func strokeSubSeries(
        layer: inout GraphicsContext,
        times: [Double],
        values: [Double],
        vis: ClosedRange<Int>,
        mapper: ChartCoordinateMapper,
        scale: SubPaneScale,
        color: Color,
        lineWidth: CGFloat
    ) {
        guard values.count == times.count && !times.isEmpty else { return }
        let start = max(0, vis.lowerBound - 1)
        let end = min(times.count - 1, vis.upperBound + 1)
        guard start <= end else { return }
        var path = Path()
        var penDown = false
        for i in start...end {
            let v = values[i]
            guard v.isFinite else { penDown = false; continue }
            let pt = CGPoint(x: mapper.x(atTime: times[i]), y: scale.y(for: v))
            if !penDown { path.move(to: pt); penDown = true } else { path.addLine(to: pt) }
        }
        if !path.isEmpty { layer.stroke(path, with: .color(color), lineWidth: lineWidth) }
    }

    // MARK: - SwiftUI Sub-Pane Top-Left Legend Bars (Title + Readouts + Eye / Gear / Close)

    @ViewBuilder
    func subPaneHeadersOverlay(metrics: ChartLayoutMetrics, mapper: ChartCoordinateMapper?) -> some View {
        let hoverIdx: Int? = {
            guard let hover = controller.hoverPoint, metrics.allPlotsRect.contains(hover), let mapper else { return nil }
            return mapper.nearestCandleIndex(atTime: mapper.time(atX: hover.x))
        }()
        let lastIdx = max(0, activeBars.count - 1)
        let readoutIdx = hoverIdx ?? lastIdx

        ZStack(alignment: .topLeading) {
            ForEach(metrics.subPanes) { pane in
                let isHidden = config.wrappedValue.hiddenSubPanes.contains(pane.kind)
                SubPaneHeaderRow(
                    title: subPaneLegendTitle(for: pane.kind),
                    readouts: subPaneReadouts(for: pane.kind, at: readoutIdx),
                    isHidden: isHidden,
                    palette: palette,
                    onToggleHide: {
                        if isHidden {
                            config.wrappedValue.hiddenSubPanes.remove(pane.kind)
                        } else {
                            config.wrappedValue.hiddenSubPanes.insert(pane.kind)
                        }
                    },
                    onOpenSettings: pane.kind.settingsTarget.map { target in
                        { onOpenIndicatorSettings(target) }
                    },
                    onClose: {
                        config.wrappedValue.disableSubPane(pane.kind)
                    }
                )
                .offset(x: 10, y: pane.plotRect.minY + 3)
            }
        }
    }

    private func subPaneLegendTitle(for kind: ChartSubPaneKind) -> String {
        switch kind {
        case .spikeBurstV131:
            let s = indicatorSettings.spikeBurstV131
            return "SPIKE V13.1 · \(s.mode.label)"
        case .spikeBurstV9:
            return "SPIKE V9 · 标的量能时段过滤"
        case .spikeBurstV1:
            return "SPIKE 强劲爆发 V1"
        case .fanshenV1:
            let s = indicatorSettings.fanshenV1
            return "翻身版本 V1 (\(s.periodK), \(s.smoothK), \(s.periodD)) + WVF"
        case .stochastic:
            let s = indicatorSettings.stochastic
            return "Stoch \(s.periodK) \(s.smoothK) \(s.periodD)"
        case .weightedFunding:
            let coin = SpikeIndicatorMath.baseCurrency(from: replayPayload?.symbol ?? symbol)
            let source = config.wrappedValue.weightedFundingSource ?? .coinBoss
            let name = source == .coinBoss ? "CoinBoss 1H 快照" : "CoinGlass " + activePeriod.label
            return "\(kind.shortTitle) · \(coin) · \(name)"
        }
    }

    private func subPaneReadouts(for kind: ChartSubPaneKind, at idx: Int) -> [(String, Color)] {
        switch kind {
        case .stochastic:
            guard idx >= 0 && idx < stochastic.k.count else { return [] }
            let s = indicatorSettings.stochastic
            var items: [(String, Color)] = []
            if stochastic.k[idx].isFinite { items.append((String(format: "%.2f", stochastic.k[idx]), Color(hex: s.kColorHex))) }
            if stochastic.d[idx].isFinite { items.append((String(format: "%.2f", stochastic.d[idx]), Color(hex: s.dColorHex))) }
            return items

        case .fanshenV1:
            guard idx >= 0 && idx < fanshenV1.k.count else { return [] }
            let s = indicatorSettings.fanshenV1
            var items: [(String, Color)] = []
            if fanshenV1.k[idx].isFinite { items.append((String(format: "K %.2f", fanshenV1.k[idx]), Color(hex: s.kColorHex))) }
            if fanshenV1.d[idx].isFinite { items.append((String(format: "D %.2f", fanshenV1.d[idx]), Color(hex: s.dColorHex))) }
            if fanshenV1.wvf[idx].isFinite {
                let c = fanshenV1.wvfGreen[idx] ? Color(hex: s.wvfLimeHex) : Color(hex: s.wvfGrayHex)
                items.append((String(format: "WVF %.2f", fanshenV1.wvf[idx]), c))
            }
            return items

        case .spikeBurstV1, .spikeBurstV9, .spikeBurstV131:
            let data = burstSubPaneData(for: kind)
            guard idx >= 0 && idx < data.md.count else { return [] }
            var items: [(String, Color)] = []
            if data.md[idx].isFinite { items.append((formatSubAxisValue(data.md[idx], kind: kind), Color(hex: 0x4679C9))) }
            if idx < data.sb.count && data.sb[idx].isFinite { items.append((formatSubAxisValue(data.sb[idx], kind: kind), Color(hex: 0xCB882A))) }
            return items

        case .weightedFunding:
            guard let weightedFunding else {
                return [(activeBars.isEmpty ? "等待行情" : "加载中…", palette.canvasTextMuted)]
            }
            if let message = weightedFunding.message { return [(message, Color(hex: 0xEB9D38))] }
            guard let rate = fundingValue(for: kind, at: idx, asOf: fundingAsOf) else {
                return [("该时段暂无数据", palette.canvasTextMuted)]
            }
            return [(String(format: "%.6f%%", rate), Color(hex: palette.darkCanvas ? 0x91BFDB : 0x315D79))]
        }
    }
}

private struct SubPaneHeaderRow: View {
    @Environment(\.appDensity) private var density

    let title: String
    let readouts: [(String, Color)]
    let isHidden: Bool
    let palette: TerminalPalette
    let onToggleHide: () -> Void
    let onOpenSettings: (() -> Void)?
    let onClose: () -> Void

    @State private var isHovered = false

    var body: some View {
        HStack(spacing: 6) {
            Text(title)
                .font(annotationFont(11, weight: .medium))
                .foregroundStyle(isHidden ? palette.canvasTextMuted : palette.canvasTextSecondary)
                .lineLimit(1)

            if !isHidden {
                ForEach(Array(readouts.enumerated()), id: \.offset) { _, item in
                    Text(item.0)
                        .font(annotationFont(10.5, weight: .regular))
                        .monospacedDigit()
                        .foregroundStyle(item.1)
                }
            }

            HStack(spacing: 2) {
                Button(action: onToggleHide) {
                    Image(systemName: isHidden ? "eye.slash" : "eye")
                        .font(annotationFont(10))
                        .foregroundStyle(palette.canvasTextSecondary)
                        .frame(width: 18, height: 16)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .help(isHidden ? "显示指标" : "隐藏指标")

                if let onOpenSettings {
                    Button(action: onOpenSettings) {
                        Image(systemName: "gearshape")
                            .font(annotationFont(10))
                            .foregroundStyle(palette.canvasTextSecondary)
                            .frame(width: 18, height: 16)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .help("设置参数与样式")
                }

                Button(action: onClose) {
                    Image(systemName: "xmark")
                        .font(annotationFont(9.5, weight: .semibold))
                        .foregroundStyle(palette.canvasTextSecondary)
                        .frame(width: 18, height: 16)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .help("移除此指标")
            }
            .opacity(isHovered || isHidden ? 1.0 : 0.35)
        }
        .padding(.horizontal, 5)
        .padding(.vertical, 2)
        .background(palette.canvasBg.opacity(isHovered ? 0.82 : 0.45))
        .clipShape(RoundedRectangle(cornerRadius: 4))
        .onHover { isHovered = $0 }
    }

    private func annotationFont(
        _ baseSize: CGFloat,
        weight: Font.Weight = .regular,
        design: Font.Design = .default
    ) -> Font {
        .system(size: density.annotationFontSize(for: baseSize), weight: weight, design: design)
    }
}

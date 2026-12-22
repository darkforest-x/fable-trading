import AppKit
import SwiftUI

extension DesktopCandleCanvas {

    // MARK: - Unified Candle Color Override Priority (V13.1 > V9 > V1 > Momentum V1)

    /// Returns a candle color override for `barIndex` if any active indicator paints that bar.
    /// Returns `nil` when normal V1.9 / user candlestick palette should apply.
    func indicatorCandleColorOverride(at barIndex: Int) -> Color? {
        let cfg = config.wrappedValue
        if cfg.showSpikeBurstV131 && !cfg.hiddenSubPanes.contains(.spikeBurstV131)
            && barIndex < spikeBurstV131.barColors.count,
           let hex = spikeBurstV131.barColors[barIndex] {
            return resolveBurstColor(hex)
        }
        if cfg.showSpikeBurstV9 && !cfg.hiddenSubPanes.contains(.spikeBurstV9)
            && indicatorSettings.spikeBurstV9.colorSignalBars
            && barIndex < spikeBurstV9.barColors.count,
           let hex = spikeBurstV9.barColors[barIndex] {
            return resolveBurstColor(hex)
        }
        if cfg.showSpikeBurstV1 && !cfg.hiddenSubPanes.contains(.spikeBurstV1)
            && indicatorSettings.spikeBurstV1.colorSignalBars
            && barIndex < spikeBurstV1.barColors.count,
           let hex = spikeBurstV1.barColors[barIndex] {
            return resolveBurstColor(hex)
        }
        if cfg.showMomentumV1 && indicatorSettings.momentumV1.colorCandles
            && barIndex < momentumV1.barColors.count,
           let hex = momentumV1.barColors[barIndex] {
            return Color(hex: hex)
        }
        return nil
    }

    var hasAnyIndicatorCandleOverride: Bool {
        let cfg = config.wrappedValue
        if cfg.showSpikeBurstV131 && !cfg.hiddenSubPanes.contains(.spikeBurstV131) && !spikeBurstV131.barColors.isEmpty { return true }
        if cfg.showSpikeBurstV9 && !cfg.hiddenSubPanes.contains(.spikeBurstV9) && indicatorSettings.spikeBurstV9.colorSignalBars && !spikeBurstV9.barColors.isEmpty { return true }
        if cfg.showSpikeBurstV1 && !cfg.hiddenSubPanes.contains(.spikeBurstV1) && indicatorSettings.spikeBurstV1.colorSignalBars && !spikeBurstV1.barColors.isEmpty { return true }
        if cfg.showMomentumV1 && indicatorSettings.momentumV1.colorCandles && !momentumV1.barColors.isEmpty { return true }
        return false
    }

    func resolveBurstColor(_ hex: UInt32, opacity: Double = 1.0) -> Color {
        if hex == SpikeBurstV131Engine.autoContrastSentinel {
            return (palette.darkCanvas ? Color.white : Color.black).opacity(opacity)
        }
        return Color(hex: hex, opacity: opacity)
    }

    // MARK: - Main Plot Underlay (Behind Candles)

    func drawBurstAndMomentumUnderlay(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper) {
        let cfg = config.wrappedValue
        let curBars = activeBars
        guard let vis = mapper.visibleIndexRange(), !curBars.isEmpty else { return }

        // 1. SPIKE Burst V1: quiet zones + six MAs + risk band fill
        if cfg.showSpikeBurstV1 && !cfg.hiddenSubPanes.contains(.spikeBurstV1) && !spikeBurstV1.isEmpty {
            let s = indicatorSettings.spikeBurstV1
            if s.showZone && !spikeBurstV1.zones.isEmpty {
                drawBurstZones(ctx: &ctx, zones: spikeBurstV1.zones, mapper: mapper)
            }
            if s.showRisk {
                drawRiskBandFill(ctx: &ctx, times: spikeBurstV1.times, lineA: spikeBurstV1.visibleInitial, lineB: spikeBurstV1.visibleEntry, vis: vis, mapper: mapper)
            }
            if s.showMas {
                drawBurstSixMAs(ctx: &ctx, times: spikeBurstV1.times, six: spikeBurstV1.sixMA, vis: vis, mapper: mapper)
            }
        }

        // 2. SPIKE V9: BB compression channel + RR boxes + six MAs
        if cfg.showSpikeBurstV9 && !cfg.hiddenSubPanes.contains(.spikeBurstV9) && !spikeBurstV9.isEmpty {
            let s = indicatorSettings.spikeBurstV9
            if s.showBb {
                drawBurstBB(
                    ctx: &ctx, times: spikeBurstV9.times, bb: spikeBurstV9.bb, vis: vis, mapper: mapper,
                    channelHex: s.bbChannelHex, compressionHex: s.bbCompressionHex
                )
            }
            if s.showRisk {
                if s.rrShow {
                    drawRRBoxGroups(ctx: &ctx, groups: spikeBurstV9.rrGroups, mapper: mapper)
                } else {
                    drawRiskBandFill(ctx: &ctx, times: spikeBurstV9.times, lineA: spikeBurstV9.visibleInitial, lineB: spikeBurstV9.visibleEntry, vis: vis, mapper: mapper)
                }
            }
            if s.showMas {
                drawBurstSixMAs(ctx: &ctx, times: spikeBurstV9.times, six: spikeBurstV9.sixMA, vis: vis, mapper: mapper)
            }
        }

        // 3. SPIKE V13.1: BB compression + RR boxes + V13 retest boxes + six MAs + HTF stepline
        if cfg.showSpikeBurstV131 && !cfg.hiddenSubPanes.contains(.spikeBurstV131) && !spikeBurstV131.isEmpty {
            let s = indicatorSettings.spikeBurstV131
            if s.showBb && !s.minimalMode {
                drawBurstBB(
                    ctx: &ctx, times: spikeBurstV131.times, bb: spikeBurstV131.bb, vis: vis, mapper: mapper,
                    channelHex: 0x7D8490, compressionHex: 0xAD7B29
                )
            }
            if !spikeBurstV131.rrGroups.isEmpty {
                drawRRBoxGroups(ctx: &ctx, groups: spikeBurstV131.rrGroups, mapper: mapper)
            } else if !spikeBurstV131.visibleInitial.isEmpty && !s.rrShow {
                drawRiskBandFill(ctx: &ctx, times: spikeBurstV131.times, lineA: spikeBurstV131.visibleInitial, lineB: spikeBurstV131.visibleEntry, vis: vis, mapper: mapper)
            }
            if !spikeBurstV131.v130Boxes.isEmpty {
                drawV130RetestBoxes(ctx: &ctx, boxes: spikeBurstV131.v130Boxes, mapper: mapper)
            }
            if !spikeBurstV131.sixMA.s20.isEmpty {
                drawBurstSixMAs(ctx: &ctx, times: spikeBurstV131.times, six: spikeBurstV131.sixMA, vis: vis, mapper: mapper)
            }
            if !spikeBurstV131.htfFilterLine.isEmpty {
                drawStepLineSeries(ctx: &ctx, times: spikeBurstV131.times, values: spikeBurstV131.htfFilterLine, vis: vis, mapper: mapper, color: Color(hex: 0xC18CFA), lineWidth: 2.0)
            }
        }

        // 4. 动能指标 1.0: MA line
        if cfg.showMomentumV1 && indicatorSettings.momentumV1.showMA && !momentumV1.isEmpty {
            let maCol: Color = palette.darkCanvas ? Color(hex: 0xD1D4DC, opacity: 0.78) : Color(hex: 0x070706, opacity: 0.85)
            drawLineBreakSeries(ctx: &ctx, times: momentumV1.times, values: momentumV1.ma, vis: vis, mapper: mapper, color: maCol, lineWidth: 1.2)
        }
    }

    // MARK: - Main Plot Overlay (Above Candles)

    func drawBurstAndMomentumOverlay(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper) {
        let cfg = config.wrappedValue
        let curBars = activeBars
        guard let vis = mapper.visibleIndexRange(), !curBars.isEmpty else { return }

        // 1. 动能指标 1.0: Diamonds, S/R levels, alert tags, live Osc pill & 21-cell vertical gauge
        if cfg.showMomentumV1 && !momentumV1.isEmpty {
            drawMomentumV1Overlay(ctx: &ctx, snap: momentumV1, vis: vis, mapper: mapper)
        }

        // 2. SPIKE Burst V1: protection/initial/entry lines + labels + live tag
        if cfg.showSpikeBurstV1 && !cfg.hiddenSubPanes.contains(.spikeBurstV1) && !spikeBurstV1.isEmpty {
            let s = indicatorSettings.spikeBurstV1
            if s.showRisk {
                drawArmedProtectionLine(ctx: &ctx, times: spikeBurstV1.times, values: spikeBurstV1.visibleProtection, armed: spikeBurstV1.visibleProtectionArmed, vis: vis, mapper: mapper, lineWidth: 2.0)
                drawLineBreakSeries(ctx: &ctx, times: spikeBurstV1.times, values: spikeBurstV1.visibleInitial, vis: vis, mapper: mapper, color: Color(hex: SpikeBurstV1Engine.bearHex, opacity: 0.45), lineWidth: 1.0)
                drawLineBreakSeries(ctx: &ctx, times: spikeBurstV1.times, values: spikeBurstV1.visibleEntry, vis: vis, mapper: mapper, color: palette.canvasTextPrimary.opacity(0.40), lineWidth: 1.0)
            }
            drawBurstLabels(ctx: &ctx, labels: spikeBurstV1.labels, mapper: mapper)
            if s.showRisk, let liveTag = spikeBurstV1.liveProtectionTag {
                drawBurstLabels(ctx: &ctx, labels: [liveTag], mapper: mapper)
            }
        }

        // 3. SPIKE V9: protection/entry lines + signal triangles + labels
        if cfg.showSpikeBurstV9 && !cfg.hiddenSubPanes.contains(.spikeBurstV9) && !spikeBurstV9.isEmpty {
            let s = indicatorSettings.spikeBurstV9
            if s.showRisk {
                drawV9ProtectionLines(
                    ctx: &ctx, times: spikeBurstV9.times,
                    protection: spikeBurstV9.visibleProtection, armed: spikeBurstV9.visibleProtectionArmed,
                    initial: spikeBurstV9.visibleInitial, entry: spikeBurstV9.visibleEntry,
                    rrShow: s.rrShow, vis: vis, mapper: mapper
                )
            }
            drawV9Triangles(ctx: &ctx, triangles: spikeBurstV9.triangles, vis: vis, mapper: mapper)
            drawBurstLabels(ctx: &ctx, labels: spikeBurstV9.labels, mapper: mapper)
        }

        // 4. SPIKE V13.1: trendlines, A/B/C, protection/V12.8/V13.0 lines & dots, triangles & labels
        if cfg.showSpikeBurstV131 && !cfg.hiddenSubPanes.contains(.spikeBurstV131) && !spikeBurstV131.isEmpty {
            let s = indicatorSettings.spikeBurstV131
            if !spikeBurstV131.trendlines.isEmpty {
                drawV131Trendlines(ctx: &ctx, lines: spikeBurstV131.trendlines, mapper: mapper)
            }
            if !spikeBurstV131.visibleProtection.isEmpty {
                drawV9ProtectionLines(
                    ctx: &ctx, times: spikeBurstV131.times,
                    protection: spikeBurstV131.visibleProtection, armed: spikeBurstV131.visibleProtectionArmed,
                    initial: spikeBurstV131.visibleInitial, entry: spikeBurstV131.visibleEntry,
                    rrShow: s.rrShow, vis: vis, mapper: mapper
                )
            }
            if !spikeBurstV131.v128StructuralStop.isEmpty {
                drawLineBreakSeries(ctx: &ctx, times: spikeBurstV131.times, values: spikeBurstV131.v128StructuralStop, vis: vis, mapper: mapper, color: Color(hex: SpikeBurstV131Engine.goldHex, opacity: 0.82), lineWidth: 1.2)
            }
            if !spikeBurstV131.v130Protection.isEmpty {
                drawLineBreakSeries(ctx: &ctx, times: spikeBurstV131.times, values: spikeBurstV131.v130Protection, vis: vis, mapper: mapper, color: Color(hex: SpikeBurstV131Engine.bearHex, opacity: 0.90), lineWidth: 1.3)
                drawLineBreakSeries(ctx: &ctx, times: spikeBurstV131.times, values: spikeBurstV131.v130Entry, vis: vis, mapper: mapper, color: palette.canvasTextPrimary.opacity(0.60), lineWidth: 1.0)
            }
            if s.mode == .retest && s.showLevels && !s.minimalMode {
                drawCircleDotsSeries(ctx: &ctx, times: spikeBurstV131.times, values: spikeBurstV131.v130WaitingLevel, vis: vis, mapper: mapper, color: Color(hex: SpikeBurstV131Engine.goldHex, opacity: 0.72), radius: 2.3)
                drawCircleDotsSeries(ctx: &ctx, times: spikeBurstV131.times, values: spikeBurstV131.v130WaitingExtreme, vis: vis, mapper: mapper, color: Color(hex: SpikeBurstV131Engine.blueHex, opacity: 0.65), radius: 2.3)
            }
            drawV9Triangles(ctx: &ctx, triangles: spikeBurstV131.triangles, vis: vis, mapper: mapper)
            drawBurstLabels(ctx: &ctx, labels: spikeBurstV131.abcMarks, mapper: mapper)
            drawBurstLabels(ctx: &ctx, labels: spikeBurstV131.labels, mapper: mapper)
        }

        // 5. Optional main-chart ✓ / × overlay for 翻身版本 V1 (default OFF)
        if cfg.showFanshenV1 && indicatorSettings.fanshenV1.showMainOverlayChecks && !fanshenV1.signals.isEmpty {
            let plot = mapper.plot
            let green = Color(hex: 0x39F340)
            let red = Color(hex: 0xFF5252)
            ctx.drawLayer { layer in
                layer.clip(to: Path(plot))
                for sig in fanshenV1.signals where sig.barIndex >= vis.lowerBound && sig.barIndex <= vis.upperBound {
                    let x = mapper.x(atTime: sig.time)
                    let y = sig.isLong ? (mapper.y(forPrice: sig.priceAnchor) + 11) : (mapper.y(forPrice: sig.priceAnchor) - 11)
                    guard y >= plot.minY + 6 && y <= plot.maxY - 6 else { continue }
                    layer.draw(
                        Text(sig.isLong ? "✓" : "×").font(chartPrimaryAnnotationFont(weight: .bold)).foregroundStyle(sig.isLong ? green : red),
                        at: CGPoint(x: x, y: y)
                    )
                }
            }
        }
    }

    // MARK: - Momentum V1 Drawing Helpers

    private func drawMomentumV1Overlay(
        ctx: inout GraphicsContext,
        snap: MomentumV1Snapshot,
        vis: ClosedRange<Int>,
        mapper: ChartCoordinateMapper
    ) {
        let ms = indicatorSettings.momentumV1
        let colUp = Color(hex: ms.colUpHex)
        let colDn = Color(hex: ms.colDnHex)
        let plot = mapper.plot

        if ms.showLevels {
            drawLineBreakSeries(ctx: &ctx, times: snap.times, values: snap.upperLevel, vis: vis, mapper: mapper, color: colDn, lineWidth: 1.1)
            drawLineBreakSeries(ctx: &ctx, times: snap.times, values: snap.lowerLevel, vis: vis, mapper: mapper, color: colUp, lineWidth: 1.1)
        }

        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))

            if ms.showDiamonds {
                let r: CGFloat = 4.2
                for ev in snap.diamonds where ev.barIndex >= vis.lowerBound && ev.barIndex <= vis.upperBound {
                    let cx = mapper.x(atTime: ev.time)
                    let cy = mapper.y(forPrice: ev.price)
                    guard cy >= plot.minY - 8 && cy <= plot.maxY + 8 else { continue }
                    var d = Path()
                    d.move(to: CGPoint(x: cx, y: cy - r))
                    d.addLine(to: CGPoint(x: cx + r, y: cy))
                    d.addLine(to: CGPoint(x: cx, y: cy + r))
                    d.addLine(to: CGPoint(x: cx - r, y: cy))
                    d.closeSubpath()
                    layer.fill(d, with: .color(ev.isUpper ? colDn : colUp))
                }
            }

            if ms.useOscAlert {
                for tag in snap.alertTags where tag.barIndex >= vis.lowerBound && tag.barIndex <= vis.upperBound {
                    let cx = mapper.x(atTime: tag.time)
                    let cy = mapper.y(forPrice: tag.price)
                    guard cy >= plot.minY - 12 && cy <= plot.maxY + 12 else { continue }
                    let bg = tag.isUp ? Color(hex: 0x0B0C10, opacity: 0.90) : Color(hex: 0xE53935, opacity: 0.92)
                    let txt = tag.isUp ? "动能↑" : "动能↓"
                    let resolved = layer.resolve(Text(txt).font(chartPrimaryAnnotationFont(weight: .semibold)).foregroundStyle(Color.white))
                    let sz = resolved.measure(in: CGSize(width: 80, height: 20))
                    let w = sz.width + 10, h = sz.height + 5
                    let tipH: CGFloat = 4
                    let rect = tag.isUp
                        ? CGRect(x: cx - w * 0.5, y: cy - tipH - h, width: w, height: h)
                        : CGRect(x: cx - w * 0.5, y: cy + tipH, width: w, height: h)
                    var tip = Path()
                    tip.move(to: CGPoint(x: cx, y: cy))
                    if tag.isUp {
                        tip.addLine(to: CGPoint(x: cx - 3.5, y: cy - tipH - 0.5))
                        tip.addLine(to: CGPoint(x: cx + 3.5, y: cy - tipH - 0.5))
                    } else {
                        tip.addLine(to: CGPoint(x: cx - 3.5, y: cy + tipH + 0.5))
                        tip.addLine(to: CGPoint(x: cx + 3.5, y: cy + tipH + 0.5))
                    }
                    tip.closeSubpath()
                    layer.fill(tip, with: .color(bg))
                    layer.fill(Path(roundedRect: rect, cornerRadius: 3.5), with: .color(bg))
                    layer.draw(resolved, at: CGPoint(x: rect.midX, y: rect.midY))
                }
            }

            // Live Osc percentage badge at latest close
            if ms.showOscLabel, let oscVal = snap.latestOsc, let t = snap.latestTime, let c = snap.latestClose {
                let x = mapper.x(atTime: t) + 8
                let y = mapper.y(forPrice: c)
                if x < plot.maxX - 18 && y >= plot.minY + 10 && y <= plot.maxY - 10 {
                    let txt = String(format: "Osc: %.2f%%", oscVal)
                    let resolved = layer.resolve(Text(txt).font(chartPrimaryAnnotationFont(weight: .semibold)).monospacedDigit().foregroundStyle(Color.white))
                    let sz = resolved.measure(in: CGSize(width: 120, height: 20))
                    let w = sz.width + 12, h = sz.height + 6
                    let bg = Color(hex: snap.latestColorHex ?? ms.colUpHex)
                    let rect = CGRect(x: min(x + 5, plot.maxX - w - 42), y: y - h * 0.5, width: w, height: h)
                    var tip = Path()
                    tip.move(to: CGPoint(x: rect.minX - 5, y: y))
                    tip.addLine(to: CGPoint(x: rect.minX + 0.5, y: y - 4))
                    tip.addLine(to: CGPoint(x: rect.minX + 0.5, y: y + 4))
                    tip.closeSubpath()
                    layer.fill(tip, with: .color(bg))
                    layer.fill(Path(roundedRect: rect, cornerRadius: 4), with: .color(bg))
                    layer.draw(resolved, at: CGPoint(x: rect.midX, y: rect.midY))
                }
            }

            // 1:1 `source_momentum_v1.pine` middle-right 21-cell vertical momentum gauge table
            if ms.showGaugeTable, let oscVal = snap.latestOsc, plot.height >= 190 {
                let cellW: CGFloat = 34
                let cellH: CGFloat = min(9.0, max(6.0, (plot.height * 0.42) / 21.0))
                let totalH = cellH * 21.0
                let ox = plot.maxX - cellW - 8
                let oy = plot.midY - totalH * 0.5
                let outerRect = CGRect(x: ox, y: oy, width: cellW, height: totalH)
                layer.fill(Path(outerRect), with: .color(palette.canvasBg.opacity(0.85)))

                let steps = min(10, Int(abs(oscVal / 10.0)))
                let isPos = Int(oscVal / 10.0) > 0
                for row in 0...20 {
                    let rRect = CGRect(x: ox, y: oy + CGFloat(row) * cellH, width: cellW, height: cellH)
                    if row == 10 {
                        layer.draw(Text("x").font(chartAnnotationFont(7.5)).foregroundStyle(palette.canvasTextMuted), at: CGPoint(x: rRect.midX, y: rRect.midY))
                    }
                }
                for s in 0...steps {
                    let row = isPos ? (10 - s) : (10 + s)
                    guard row >= 0 && row <= 20 else { continue }
                    let rRect = CGRect(x: ox, y: oy + CGFloat(row) * cellH, width: cellW, height: cellH)
                    let hex = SpikeIndicatorMath.gradientHex(value: Double(row), minVal: 0, maxVal: 20, lowHex: ms.colUpHex, highHex: ms.colDnHex)
                    layer.fill(Path(rRect), with: .color(Color(hex: hex, opacity: 0.90)))
                    if s == 0 {
                        layer.draw(Text("0%").font(chartAnnotationFont(7.5, weight: .semibold)).foregroundStyle(Color.white), at: CGPoint(x: rRect.midX, y: rRect.midY))
                    } else if s == steps {
                        let pctTxt = String(format: "%.0f%%", oscVal)
                        layer.draw(Text(pctTxt).font(chartAnnotationFont(7.5, weight: .bold)).monospacedDigit().foregroundStyle(Color.white), at: CGPoint(x: rRect.midX, y: rRect.midY))
                    }
                }
                layer.stroke(Path(outerRect), with: .color(palette.canvasTextSecondary.opacity(0.55)), lineWidth: 1.0)
            }
        }
    }

    // MARK: - Shared SPIKE Burst Drawing Primitives

    private func drawBurstZones(ctx: inout GraphicsContext, zones: [BurstZoneBox], mapper: ChartCoordinateMapper) {
        let plot = mapper.plot
        let visLeft = mapper.time(atX: plot.minX)
        let visRight = mapper.time(atX: plot.maxX)
        let fillCol = Color(hex: SpikeBurstV1Engine.goldHex, opacity: 0.08)
        let borderCol = Color(hex: SpikeBurstV1Engine.goldHex, opacity: 0.38)
        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))
            for z in zones {
                guard z.endTime >= visLeft && z.startTime <= visRight else { continue }
                let x1 = mapper.x(atTime: z.startTime)
                let x2 = max(x1 + 2, mapper.x(atTime: z.endTime))
                let y1 = mapper.y(forPrice: z.top)
                let y2 = mapper.y(forPrice: z.bottom)
                let rect = CGRect(x: x1, y: min(y1, y2), width: x2 - x1, height: max(1, abs(y2 - y1)))
                layer.fill(Path(rect), with: .color(fillCol))
                layer.stroke(Path(rect), with: .color(borderCol), lineWidth: 0.9)
            }
        }
    }

    private func drawBurstSixMAs(
        ctx: inout GraphicsContext,
        times: [Double],
        six: BurstSixMASnapshot,
        vis: ClosedRange<Int>,
        mapper: ChartCoordinateMapper
    ) {
        let bull = SpikeBurstV1Engine.bullHex
        let blue = SpikeBurstV1Engine.blueHex
        let ink = palette.canvasTextPrimary
        let pairs: [([Double], Color)] = [
            (six.s20, Color(hex: bull, opacity: 0.62)),
            (six.e20, Color(hex: bull, opacity: 0.42)),
            (six.s60, Color(hex: blue, opacity: 0.60)),
            (six.e60, Color(hex: blue, opacity: 0.40)),
            (six.s120, ink.opacity(0.52)),
            (six.e120, ink.opacity(0.34)),
        ]
        for (vals, col) in pairs where vals.count == times.count {
            drawLineBreakSeries(ctx: &ctx, times: times, values: vals, vis: vis, mapper: mapper, color: col, lineWidth: 1.0)
        }
    }

    private func drawBurstBB(
        ctx: inout GraphicsContext,
        times: [Double],
        bb: BurstBBChannelSnapshot,
        vis: ClosedRange<Int>,
        mapper: ChartCoordinateMapper,
        channelHex: UInt32,
        compressionHex: UInt32
    ) {
        guard bb.upper.count == times.count && bb.lower.count == times.count else { return }
        let start = max(0, vis.lowerBound - 1)
        let end = min(times.count - 1, vis.upperBound + 1)
        guard start <= end else { return }

        // Compression zone shaded fill
        let compFill = Color(hex: compressionHex, opacity: 0.11)
        ctx.drawLayer { layer in
            layer.clip(to: Path(mapper.plot))
            var pts: [(x: CGFloat, yU: CGFloat, yL: CGFloat)] = []
            func flush() {
                guard pts.count >= 2 else { pts.removeAll(); return }
                var p = Path()
                p.move(to: CGPoint(x: pts[0].x, y: pts[0].yU))
                for pt in pts.dropFirst() { p.addLine(to: CGPoint(x: pt.x, y: pt.yU)) }
                for pt in pts.reversed() { p.addLine(to: CGPoint(x: pt.x, y: pt.yL)) }
                p.closeSubpath()
                layer.fill(p, with: .color(compFill))
                pts.removeAll()
            }
            for i in start...end {
                let u = bb.upper[i], l = bb.lower[i]
                if i < bb.compressed.count && bb.compressed[i] && u.isFinite && l.isFinite {
                    pts.append((mapper.x(atTime: times[i]), mapper.y(forPrice: u), mapper.y(forPrice: l)))
                } else {
                    flush()
                }
            }
            flush()
        }

        let chanCol = Color(hex: channelHex, opacity: 0.52)
        drawLineBreakSeries(ctx: &ctx, times: times, values: bb.upper, vis: vis, mapper: mapper, color: chanCol, lineWidth: 1.0)
        drawLineBreakSeries(ctx: &ctx, times: times, values: bb.lower, vis: vis, mapper: mapper, color: chanCol, lineWidth: 1.0)
        if bb.basis.count == times.count {
            drawLineBreakSeries(ctx: &ctx, times: times, values: bb.basis, vis: vis, mapper: mapper, color: chanCol.opacity(0.75), lineWidth: 1.0)
        }
    }

    private func drawRiskBandFill(
        ctx: inout GraphicsContext,
        times: [Double],
        lineA: [Double],
        lineB: [Double],
        vis: ClosedRange<Int>,
        mapper: ChartCoordinateMapper
    ) {
        guard lineA.count == times.count && lineB.count == times.count else { return }
        let start = max(0, vis.lowerBound - 1)
        let end = min(times.count - 1, vis.upperBound + 1)
        guard start <= end else { return }
        let fillCol = Color(hex: SpikeBurstV1Engine.bearHex, opacity: 0.08)
        ctx.drawLayer { layer in
            layer.clip(to: Path(mapper.plot))
            var pts: [(x: CGFloat, yA: CGFloat, yB: CGFloat)] = []
            func flush() {
                guard pts.count >= 2 else { pts.removeAll(); return }
                var p = Path()
                p.move(to: CGPoint(x: pts[0].x, y: pts[0].yA))
                for pt in pts.dropFirst() { p.addLine(to: CGPoint(x: pt.x, y: pt.yA)) }
                for pt in pts.reversed() { p.addLine(to: CGPoint(x: pt.x, y: pt.yB)) }
                p.closeSubpath()
                layer.fill(p, with: .color(fillCol))
                pts.removeAll()
            }
            for i in start...end {
                let a = lineA[i], b = lineB[i]
                if a.isFinite && b.isFinite {
                    pts.append((mapper.x(atTime: times[i]), mapper.y(forPrice: a), mapper.y(forPrice: b)))
                } else {
                    flush()
                }
            }
            flush()
        }
    }

    private func drawRRBoxGroups(ctx: inout GraphicsContext, groups: [BurstRRBoxGroup], mapper: ChartCoordinateMapper) {
        let plot = mapper.plot
        let visLeft = mapper.time(atX: plot.minX)
        let visRight = mapper.time(atX: plot.maxX)
        let bearFill = Color(hex: SpikeBurstV9Engine.bearHex, opacity: 0.10)
        let bearBorder = Color(hex: SpikeBurstV9Engine.bearHex, opacity: 0.55)
        let bullFill = Color(hex: SpikeBurstV9Engine.bullHex, opacity: 0.10)
        let bullBorder = Color(hex: SpikeBurstV9Engine.bullHex, opacity: 0.55)

        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))
            for g in groups where !g.hidden {
                guard g.endTime >= visLeft && g.startTime <= visRight else { continue }
                let x1 = mapper.x(atTime: g.startTime)
                let x2 = max(x1 + 3, mapper.x(atTime: g.endTime))
                let yEntry = mapper.y(forPrice: g.entry)
                let yStop = mapper.y(forPrice: g.stop)
                let riskRect = CGRect(x: x1, y: min(yEntry, yStop), width: x2 - x1, height: max(1, abs(yStop - yEntry)))
                layer.fill(Path(riskRect), with: .color(bearFill))
                layer.stroke(Path(riskRect), with: .color(bearBorder), lineWidth: 0.9)

                if g.rewardExtent > 0 {
                    let yRew = mapper.y(forPrice: g.rewardExtent)
                    let rewRect = CGRect(x: x1, y: min(yEntry, yRew), width: x2 - x1, height: max(1, abs(yRew - yEntry)))
                    layer.fill(Path(rewRect), with: .color(bullFill))
                    layer.stroke(Path(rewRect), with: .color(bullBorder), lineWidth: 0.9)
                }

                // Target & milestone dashed lines
                for ln in g.targetLines + g.milestoneLines {
                    let ly = snapHalf(mapper.y(forPrice: ln.price))
                    guard ly >= plot.minY - 2 && ly <= plot.maxY + 2 else { continue }
                    let lx1 = max(plot.minX, mapper.x(atTime: ln.startTime))
                    let lx2 = min(plot.maxX, mapper.x(atTime: ln.endTime))
                    guard lx2 > lx1 else { continue }
                    var p = Path()
                    p.move(to: CGPoint(x: lx1, y: ly)); p.addLine(to: CGPoint(x: lx2, y: ly))
                    layer.stroke(p, with: .color(Color(hex: ln.colorHex, opacity: ln.opacity)), style: StrokeStyle(lineWidth: ln.lineWidth, dash: [4, 3]))
                }

                // Exit dashed line & exit ±xR text
                if let xp = g.exitPrice, let gr = g.exitGrossR {
                    let xy = snapHalf(mapper.y(forPrice: xp))
                    let tone = Color(hex: gr >= 0 ? SpikeBurstV9Engine.bullHex : SpikeBurstV9Engine.bearHex)
                    var ep = Path()
                    ep.move(to: CGPoint(x: max(plot.minX, x1), y: xy))
                    ep.addLine(to: CGPoint(x: min(plot.maxX, x2), y: xy))
                    layer.stroke(ep, with: .color(tone), style: StrokeStyle(lineWidth: 1.6, dash: [5, 3]))
                    if x2 >= plot.minX && x2 <= plot.maxX {
                        let txt = String(format: "exit %@%.2fR", gr > 0 ? "+" : "", gr)
                    layer.draw(Text(txt).font(chartPrimaryAnnotationFont(weight: .semibold)).monospacedDigit().foregroundStyle(tone), at: CGPoint(x: x2 + 4, y: xy), anchor: .leading)
                    }
                }

                // Right-edge compact price captions when box is wide enough
                if (x2 - x1) >= 24 && x2 >= plot.minX && x2 <= plot.maxX - 8 {
                    let tagX = x2 + 4
                    layer.draw(Text(g.entryTagText).font(chartPrimaryAnnotationFont(weight: .medium)).monospacedDigit().foregroundStyle(palette.canvasTextPrimary.opacity(0.85)), at: CGPoint(x: tagX, y: yEntry), anchor: .leading)
                    layer.draw(Text(g.stopTagText).font(chartPrimaryAnnotationFont(weight: .medium)).monospacedDigit().foregroundStyle(Color(hex: SpikeBurstV9Engine.bearHex)), at: CGPoint(x: tagX, y: yStop), anchor: .leading)
                    if !g.peakTagText.isEmpty && g.rewardExtent > 0 {
                        let yRew = mapper.y(forPrice: g.rewardExtent)
                        layer.draw(Text(g.peakTagText).font(chartPrimaryAnnotationFont(weight: .medium)).monospacedDigit().foregroundStyle(Color(hex: SpikeBurstV9Engine.bullHex)), at: CGPoint(x: tagX, y: yRew), anchor: .leading)
                    }
                }
            }
        }

        // Milestone & target labels
        var subLabels: [BurstChartLabel] = []
        for g in groups where !g.hidden && g.endTime >= visLeft && g.startTime <= visRight {
            subLabels.append(contentsOf: g.targetLabels)
            subLabels.append(contentsOf: g.milestoneLabels)
        }
        if !subLabels.isEmpty {
            drawBurstLabels(ctx: &ctx, labels: subLabels, mapper: mapper)
        }
    }

    private func drawV130RetestBoxes(ctx: inout GraphicsContext, boxes: [V131RetestBox], mapper: ChartCoordinateMapper) {
        let plot = mapper.plot
        let visLeft = mapper.time(atX: plot.minX)
        let visRight = mapper.time(atX: plot.maxX)
        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))
            for bx in boxes {
                guard bx.endTime >= visLeft && bx.startTime <= visRight else { continue }
                let x1 = mapper.x(atTime: bx.startTime)
                let x2 = max(x1 + 3, mapper.x(atTime: bx.endTime))
                let yE = mapper.y(forPrice: bx.entry)
                let yS = mapper.y(forPrice: bx.stop)
                let yT = mapper.y(forPrice: bx.target3R)
                let rRect = CGRect(x: x1, y: min(yE, yS), width: x2 - x1, height: max(1, abs(yS - yE)))
                layer.fill(Path(rRect), with: .color(Color(hex: SpikeBurstV131Engine.bearHex, opacity: 0.08)))
                layer.stroke(Path(rRect), with: .color(Color(hex: SpikeBurstV131Engine.bearHex, opacity: 0.45)), lineWidth: 0.9)
                let gRect = CGRect(x: x1, y: min(yE, yT), width: x2 - x1, height: max(1, abs(yT - yE)))
                layer.fill(Path(gRect), with: .color(Color(hex: SpikeBurstV131Engine.bullHex, opacity: 0.06)))
                layer.stroke(Path(gRect), with: .color(Color(hex: SpikeBurstV131Engine.bullHex, opacity: 0.35)), lineWidth: 0.9)
            }
        }
    }

    private func drawV131Trendlines(ctx: inout GraphicsContext, lines: [V131TrendPolyline], mapper: ChartCoordinateMapper) {
        let plot = mapper.plot
        let visLeftT = mapper.time(atX: plot.minX)
        let visRightT = mapper.time(atX: plot.maxX)

        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))
            for ln in lines {
                guard ln.endTime >= visLeftT && ln.startTime <= visRightT else { continue }
                let baseCol: Color = {
                    if let hex = ln.customColorHex { return Color(hex: hex, opacity: ln.opacity) }
                    return (palette.darkCanvas ? Color.white : Color.black).opacity(ln.opacity)
                }()
                let strokeStyle: StrokeStyle = {
                    if ln.dotted { return StrokeStyle(lineWidth: ln.lineWidth, lineCap: .round, dash: [2, 3]) }
                    if ln.dashed { return StrokeStyle(lineWidth: ln.lineWidth, lineCap: .round, dash: [5, 4]) }
                    return StrokeStyle(lineWidth: ln.lineWidth, lineCap: .round)
                }()

                if ln.isLogScale || mapper.isLogScale {
                    let loT = max(ln.startTime, visLeftT - activePeriod.seconds * 2)
                    let hiT = min(ln.endTime, visRightT + activePeriod.seconds * 2)
                    guard hiT > loT else { continue }
                    let steps = 40
                    var path = Path()
                    var started = false
                    for k in 0...steps {
                        let t = loT + (hiT - loT) * Double(k) / Double(steps)
                        let pv = ln.price(at: t)
                        guard pv > 1e-12 else { continue }
                        let pt = CGPoint(x: mapper.x(atTime: t), y: mapper.y(forPrice: pv))
                        if !started { path.move(to: pt); started = true } else { path.addLine(to: pt) }
                    }
                    if started { layer.stroke(path, with: .color(baseCol), style: strokeStyle) }
                } else {
                    let p1 = CGPoint(x: mapper.x(atTime: ln.startTime), y: mapper.y(forPrice: ln.startPrice))
                    let p2 = CGPoint(x: mapper.x(atTime: ln.endTime), y: mapper.y(forPrice: ln.endPrice))
                    guard let (c1, c2) = ChartLineClipper.clipSegment(p1, p2, to: plot) else { continue }
                    var path = Path()
                    path.move(to: c1); path.addLine(to: c2)
                    layer.stroke(path, with: .color(baseCol), style: strokeStyle)
                }
            }
        }
    }

    private func drawV9ProtectionLines(
        ctx: inout GraphicsContext,
        times: [Double],
        protection: [Double],
        armed: [Bool],
        initial: [Double],
        entry: [Double],
        rrShow: Bool,
        vis: ClosedRange<Int>,
        mapper: ChartCoordinateMapper
    ) {
        guard protection.count == times.count else { return }
        if rrShow {
            // Only draw protection when it has ratcheted away from initial stop (matching Pine `protectionOverlapsInitial`)
            var filteredProt = protection
            for i in 0..<filteredProt.count {
                if i < initial.count && filteredProt[i].isFinite && initial[i].isFinite && abs(filteredProt[i] - initial[i]) < 1e-12 {
                    filteredProt[i] = Double.nan
                }
            }
            drawArmedProtectionLine(ctx: &ctx, times: times, values: filteredProt, armed: armed, vis: vis, mapper: mapper, lineWidth: 1.2)
        } else {
            drawArmedProtectionLine(ctx: &ctx, times: times, values: protection, armed: armed, vis: vis, mapper: mapper, lineWidth: 1.2)
            drawLineBreakSeries(ctx: &ctx, times: times, values: initial, vis: vis, mapper: mapper, color: Color(hex: SpikeBurstV9Engine.bearHex, opacity: 0.45), lineWidth: 1.0)
        }
        drawLineBreakSeries(ctx: &ctx, times: times, values: entry, vis: vis, mapper: mapper, color: palette.canvasTextPrimary.opacity(0.40), lineWidth: 1.0)
    }

    private func drawArmedProtectionLine(
        ctx: inout GraphicsContext,
        times: [Double],
        values: [Double],
        armed: [Bool],
        vis: ClosedRange<Int>,
        mapper: ChartCoordinateMapper,
        lineWidth: CGFloat
    ) {
        guard values.count == times.count else { return }
        let start = max(0, vis.lowerBound - 1)
        let end = min(times.count - 1, vis.upperBound + 1)
        guard start <= end else { return }
        let bullCol = Color(hex: SpikeBurstV1Engine.bullHex)
        let bearCol = Color(hex: SpikeBurstV1Engine.bearHex)

        ctx.drawLayer { layer in
            layer.clip(to: Path(mapper.plot))
            var path = Path()
            var penDown = false
            var curArmed = false
            func flush() {
                if !path.isEmpty { layer.stroke(path, with: .color(curArmed ? bullCol : bearCol), lineWidth: lineWidth) }
                path = Path()
            }
            for i in start...end {
                let v = values[i]
                guard v.isFinite else { flush(); penDown = false; continue }
                let a = i < armed.count ? armed[i] : false
                let pt = CGPoint(x: mapper.x(atTime: times[i]), y: mapper.y(forPrice: v))
                if penDown && a != curArmed {
                    path.addLine(to: pt); flush()
                    curArmed = a; path.move(to: pt)
                } else if !penDown {
                    curArmed = a; path.move(to: pt); penDown = true
                } else {
                    path.addLine(to: pt)
                }
            }
            flush()
        }
    }

    private func drawV9Triangles(
        ctx: inout GraphicsContext,
        triangles: [SpikeV9SignalTriangle],
        vis: ClosedRange<Int>,
        mapper: ChartCoordinateMapper
    ) {
        guard !triangles.isEmpty else { return }
        let plot = mapper.plot
        let bullCol = Color(hex: SpikeBurstV9Engine.bullHex)
        let bearCol = Color(hex: SpikeBurstV9Engine.bearHex)
        let sz: CGFloat = 4.2
        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))
            for tri in triangles where tri.barIndex >= vis.lowerBound && tri.barIndex <= vis.upperBound {
                let cx = mapper.x(atTime: tri.time)
                let cy = tri.isLong ? (mapper.y(forPrice: tri.price) + 9) : (mapper.y(forPrice: tri.price) - 9)
                guard cy >= plot.minY + 4 && cy <= plot.maxY - 4 else { continue }
                var p = Path()
                if tri.isLong {
                    p.move(to: CGPoint(x: cx, y: cy - sz))
                    p.addLine(to: CGPoint(x: cx - sz, y: cy + sz))
                    p.addLine(to: CGPoint(x: cx + sz, y: cy + sz))
                } else {
                    p.move(to: CGPoint(x: cx, y: cy + sz))
                    p.addLine(to: CGPoint(x: cx - sz, y: cy - sz))
                    p.addLine(to: CGPoint(x: cx + sz, y: cy - sz))
                }
                p.closeSubpath()
                layer.fill(p, with: .color(tri.isLong ? bullCol : bearCol))
            }
        }
    }

    private func drawBurstLabels(ctx: inout GraphicsContext, labels: [BurstChartLabel], mapper: ChartCoordinateMapper) {
        guard !labels.isEmpty else { return }
        let plot = mapper.plot
        let visLeft = mapper.time(atX: plot.minX) - activePeriod.seconds * 2
        let visRight = mapper.time(atX: plot.maxX) + activePeriod.seconds * 2

        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))
            for lbl in labels {
                guard lbl.time >= visLeft && lbl.time <= visRight && lbl.price.isFinite else { continue }
                let cx = mapper.x(atTime: lbl.time)
                let cy = mapper.y(forPrice: lbl.price)
                guard cy >= plot.minY - 24 && cy <= plot.maxY + 24 else { continue }

                let fg = resolveBurstColor(lbl.textHex)
                let font = lbl.small
                    ? chartAnnotationFont(10, weight: lbl.bold ? .semibold : .medium)
                    : chartPrimaryAnnotationFont(weight: lbl.bold ? .semibold : .medium)
                let resolved = layer.resolve(Text(lbl.text).font(font).monospacedDigit().foregroundStyle(fg))
                let sz = resolved.measure(in: CGSize(width: 240, height: 60))

                if let bgHex = lbl.bgHex, lbl.bgOpacity > 0.01 {
                    let bg = resolveBurstColor(bgHex, opacity: lbl.bgOpacity)
                    let padX: CGFloat = 5, padY: CGFloat = 3
                    let w = sz.width + padX * 2, h = sz.height + padY * 2
                    let rect: CGRect
                    switch lbl.anchor {
                    case .below: rect = CGRect(x: cx - w * 0.5, y: cy + 5, width: w, height: h)
                    case .above: rect = CGRect(x: cx - w * 0.5, y: cy - 5 - h, width: w, height: h)
                    case .left: rect = CGRect(x: cx + 5, y: cy - h * 0.5, width: w, height: h)
                    case .none: rect = CGRect(x: cx - w * 0.5, y: cy - h * 0.5, width: w, height: h)
                    }
                    layer.fill(Path(roundedRect: rect, cornerRadius: 3.5), with: .color(bg))
                    layer.draw(resolved, at: CGPoint(x: rect.midX, y: rect.midY))
                } else {
                    let pt: CGPoint
                    switch lbl.anchor {
                    case .above: pt = CGPoint(x: cx, y: cy - 8)
                    case .below: pt = CGPoint(x: cx, y: cy + 8)
                    case .left: pt = CGPoint(x: cx + 5 + sz.width * 0.5, y: cy)
                    case .none: pt = CGPoint(x: cx, y: cy)
                    }
                    layer.draw(resolved, at: pt)
                }
            }
        }
    }

    // MARK: - Generic Series Plot Helpers

    func drawLineBreakSeries(
        ctx: inout GraphicsContext,
        times: [Double],
        values: [Double],
        vis: ClosedRange<Int>,
        mapper: ChartCoordinateMapper,
        color: Color,
        lineWidth: CGFloat
    ) {
        guard values.count == times.count && !times.isEmpty else { return }
        let start = max(0, vis.lowerBound - 1)
        let end = min(times.count - 1, vis.upperBound + 1)
        guard start <= end else { return }
        ctx.drawLayer { layer in
            layer.clip(to: Path(mapper.plot))
            var path = Path()
            var penDown = false
            for i in start...end {
                let v = values[i]
                guard v.isFinite else { penDown = false; continue }
                let pt = CGPoint(x: mapper.x(atTime: times[i]), y: mapper.y(forPrice: v))
                if !penDown { path.move(to: pt); penDown = true } else { path.addLine(to: pt) }
            }
            if !path.isEmpty { layer.stroke(path, with: .color(color), lineWidth: lineWidth) }
        }
    }

    func drawStepLineSeries(
        ctx: inout GraphicsContext,
        times: [Double],
        values: [Double],
        vis: ClosedRange<Int>,
        mapper: ChartCoordinateMapper,
        color: Color,
        lineWidth: CGFloat
    ) {
        guard values.count == times.count && !times.isEmpty else { return }
        let start = max(0, vis.lowerBound - 1)
        let end = min(times.count - 1, vis.upperBound + 1)
        guard start <= end else { return }
        ctx.drawLayer { layer in
            layer.clip(to: Path(mapper.plot))
            var path = Path()
            var lastPt: CGPoint? = nil
            for i in start...end {
                let v = values[i]
                guard v.isFinite else { lastPt = nil; continue }
                let pt = CGPoint(x: mapper.x(atTime: times[i]), y: mapper.y(forPrice: v))
                if let lp = lastPt {
                    path.addLine(to: CGPoint(x: pt.x, y: lp.y))
                    path.addLine(to: pt)
                } else {
                    path.move(to: pt)
                }
                lastPt = pt
            }
            if !path.isEmpty { layer.stroke(path, with: .color(color), lineWidth: lineWidth) }
        }
    }

    func drawCircleDotsSeries(
        ctx: inout GraphicsContext,
        times: [Double],
        values: [Double],
        vis: ClosedRange<Int>,
        mapper: ChartCoordinateMapper,
        color: Color,
        radius: CGFloat
    ) {
        guard values.count == times.count && !times.isEmpty else { return }
        let start = max(0, vis.lowerBound)
        let end = min(times.count - 1, vis.upperBound)
        guard start <= end else { return }
        ctx.drawLayer { layer in
            layer.clip(to: Path(mapper.plot))
            var p = Path()
            for i in start...end {
                let v = values[i]
                guard v.isFinite else { continue }
                let cx = mapper.x(atTime: times[i])
                let cy = mapper.y(forPrice: v)
                p.addEllipse(in: CGRect(x: cx - radius, y: cy - radius, width: radius * 2, height: radius * 2))
            }
            if !p.isEmpty { layer.fill(p, with: .color(color)) }
        }
    }
}

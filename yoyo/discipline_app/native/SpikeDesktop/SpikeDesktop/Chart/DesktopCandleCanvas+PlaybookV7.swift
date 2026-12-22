import SwiftUI

extension DesktopCandleCanvas {
    // MARK: - SPIKE V7.0 All-in-One Canvas Renderer (Ranges + Dual Anchors + Collision-Free Models + HUD)

    var isV7CanvasActive: Bool {
        config.wrappedValue.isV7Active(inStrategyReplay: replayPayload != nil)
    }

    private func v7AccentColor(kind: PlaybookV7ModelKind, isLong: Bool, stage: PlaybookV7Stage) -> Color {
        if stage == .trap { return Color(hex: 0xF05265) }
        if stage == .quietWatch { return palette.canvasTextMuted }
        if stage == .invalidated {
            return isLong ? Color(hex: 0x34C796, opacity: 0.62) : Color(hex: 0xE05A6D, opacity: 0.62)
        }
        switch kind {
        case .tl4hBreak: return Color(hex: 0x22D3EE)
        case .htfSniper: return isLong ? Color(hex: 0x34D399) : Color(hex: 0xFB7185)
        case .stretchMR: return isLong ? Color(hex: 0x10B981) : Color(hex: 0xF43F5E)
        case .m2a, .m2b: return Color(hex: 0x38BDF8)
        case .m2c, .m2d: return Color(hex: 0xF05265)
        case .m4a, .m4b, .m4c, .m4d: return Color(hex: 0xF5B74F)
        case .m1a, .m1c, .m3a: return Color(hex: 0x34C796)
        case .m1b, .m1d, .m3b: return Color(hex: 0xE05A6D)
        case .none: return palette.canvasTextSecondary
        }
    }

    /// Underlay pass (drawn BEHIND candles): built-in EMA cloud + translucent active V7 range fill + body bands.
    func drawPlaybookV7Underlay(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper) {
        guard isV7CanvasActive else { return }
        let settings = indicatorSettings.playbookV7
        let plot = mapper.plot

        if settings.showCloudBand && !playbookV7Snapshot.cloudSegments.isEmpty {
            drawCloudBands(ctx: &ctx, segments: playbookV7Snapshot.cloudSegments, mapper: mapper)
        }

        let ranges = playbookV7Snapshot.ranges
        guard !ranges.isEmpty else { return }
        let rightTime = min(replayCutoffTime ?? .infinity, mapper.time(atX: plot.maxX))
        let leftTime = mapper.time(atX: plot.minX)

        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))
            for idx in ranges.indices {
                let box = ranges[idx]
                let isLast = idx == ranges.count - 1
                if !settings.showHistoryRanges && !isLast && !box.isActive(at: rightTime) { continue }
                let endT: Double = {
                    if let inv = box.invalidatedAt { return min(inv, rightTime) }
                    if box.phase == .provisional { return rightTime }
                    if idx + 1 < ranges.count, ranges[idx + 1].phase != .provisional {
                        return min(ranges[idx + 1].readyTime, rightTime)
                    }
                    return rightTime
                }()
                let startT = min(box.highTime, box.lowTime)
                guard endT >= leftTime && startT <= rightTime else { continue }

                let x0 = max(plot.minX, mapper.x(atTime: box.phase == .provisional ? box.seedReadyTime : box.readyTime))
                let x1 = min(plot.maxX, mapper.x(atTime: endT))
                guard x1 > x0 else { continue }

                let yTop = mapper.y(forPrice: box.high)
                let yBot = mapper.y(forPrice: box.low)
                let rect = CGRect(x: x0, y: min(yTop, yBot), width: x1 - x0, height: max(2, abs(yBot - yTop)))

                if box.phase == .provisional {
                    let fillCol = palette.darkCanvas ? Color.white.opacity(0.025) : Color.black.opacity(0.025)
                    layer.fill(Path(rect), with: .color(fillCol))
                    layer.stroke(
                        Path(rect),
                        with: .color(palette.canvasTextMuted.opacity(0.55)),
                        style: StrokeStyle(lineWidth: 0.9, dash: [5, 4])
                    )
                    continue
                }

                let active = box.isActive(at: rightTime)
                if settings.showRangeFill && active {
                    let fillTint: Color = box.tier == .main
                        ? (palette.darkCanvas ? Color(hex: 0x38BDF8, opacity: 0.06) : Color(hex: 0x0284C7, opacity: 0.055))
                        : (palette.darkCanvas ? Color.white.opacity(0.038) : Color.black.opacity(0.035))
                    layer.fill(Path(rect), with: .color(fillTint))
                }

                // Dual Wick vs Body liquidity band shading on active ranges
                if settings.showBodyBounds && active && box.tier == .main {
                    let yBodyHi = mapper.y(forPrice: box.bodyHigh)
                    let yBodyLo = mapper.y(forPrice: box.bodyLow)
                    let bandColor = palette.darkCanvas ? Color(hex: 0x94A3B8, opacity: 0.07) : Color(hex: 0x475569, opacity: 0.06)
                    let upperBand = CGRect(x: x0, y: min(yTop, yBodyHi), width: x1 - x0, height: max(1, abs(yBodyHi - yTop)))
                    let lowerBand = CGRect(x: x0, y: min(yBodyLo, yBot), width: x1 - x0, height: max(1, abs(yBot - yBodyLo)))
                    layer.fill(Path(upperBand), with: .color(bandColor))
                    layer.fill(Path(lowerBand), with: .color(bandColor))
                }
            }
        }
    }

    /// Reference horizontal lines & trendlines pass (drawn over candles, returns right-axis tags).
    func drawPlaybookV7LevelsAndTrendlines(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper) -> [RayPriceTag] {
        guard isV7CanvasActive else { return [] }
        let settings = indicatorSettings.playbookV7
        let plot = mapper.plot
        let rightTime = min(replayCutoffTime ?? .infinity, mapper.time(atX: plot.maxX))
        let leftTime = mapper.time(atX: plot.minX)
        let hudHeight: CGFloat = config.wrappedValue.playbookHudCollapsed ? 48 : 196
        let hudRect = CGRect(x: plot.maxX - 432, y: plot.minY, width: 432, height: hudHeight)
        var tags: [RayPriceTag] = []

        if (settings.showTrendlines4H || settings.showSupportTrendlines4H), !playbookV7Snapshot.trendlines.isEmpty {
            let visibleTLs = playbookV7Snapshot.trendlines.filter { rec in
                rec.isSupport ? settings.showSupportTrendlines4H : settings.showTrendlines4H
            }
            if !visibleTLs.isEmpty {
                drawV19Trendlines(ctx: &ctx, recs: visibleTLs, mapper: mapper)
            }
        }

        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))

            // 1) Built-in NY Monday reference levels (Plan A: crisp solid MonH / MonL for latest week only;
            //    optional Mon ±1.618 extensions when explicitly enabled in V7 style settings)
            if settings.showMondayReference && !playbookV7Snapshot.weeks.isEmpty {
                let cutoff = replayCutoffTime ?? .infinity
                let eligible = playbookV7Snapshot.weeks.filter { $0.readyTime <= cutoff && min($0.expiresTime, cutoff) > $0.readyTime }
                if let wk = eligible.last {
                    let end = min(wk.expiresTime, cutoff)
                    if end >= leftTime && wk.readyTime <= rightTime {
                        let wicks = playbookV7Snapshot.mondayWicks[wk.weekKey]
                        let monTint = palette.mondayRange.opacity(0.76)
                        let extUpTint = palette.monday1618Upper.opacity(0.62)
                        let extDnTint = palette.monday1618Lower.opacity(0.62)

                        func drawMonLine(_ price: Double, from startT: Double, color: Color, width: CGFloat, label: String?) {
                            let y = floor(mapper.y(forPrice: price)) + 0.5
                            guard y >= plot.minY && y <= plot.maxY else { return }
                            let x0 = max(plot.minX, mapper.x(atTime: startT))
                            let x1 = min(plot.maxX, mapper.x(atTime: end))
                            guard x1 > x0 else { return }
                            var p = Path()
                            p.move(to: CGPoint(x: x0, y: y))
                            p.addLine(to: CGPoint(x: x1, y: y))
                            layer.stroke(p, with: .color(color), lineWidth: width)
                            if let label, x1 - x0 > 60 {
                                let txt = Text(label).font(chartAnnotationFont(9.5, weight: .semibold)).foregroundStyle(color.opacity(0.95))
                                let labelX = (y <= hudRect.maxY + 14 && x1 > hudRect.minX - 6) ? min(x1 - 5, hudRect.minX - 10) : (x1 - 5)
                                if labelX > x0 + 36 {
                                    layer.draw(txt, at: CGPoint(x: labelX, y: y - 2), anchor: .bottomTrailing)
                                }
                            }
                        }

                        drawMonLine(wk.high, from: wicks?.high ?? wk.readyTime, color: monTint, width: 1.0, label: "MonH")
                        drawMonLine(wk.low, from: wicks?.low ?? wk.readyTime, color: monTint, width: 1.0, label: "MonL")
                        if settings.showMondayExtensions {
                            drawMonLine(wk.upper1618, from: wk.readyTime, color: extUpTint, width: 0.9, label: "Mon +1.618")
                            drawMonLine(wk.lower1618, from: wk.readyTime, color: extDnTint, width: 0.9, label: "Mon -1.618")
                        }
                    }
                }
            }

            // 1b) HTF 1H Main SwingBox key levels projected onto lower timeframes (< 1H) for HTF-Sniper visual clarity
            if settings.showHTFLevelsOnLTF,
               activePeriod.seconds < CandlePeriod.h1.seconds,
               !playbookV7Snapshot.htfRanges.isEmpty {
                let htfConfirmed = playbookV7Snapshot.htfRanges.filter { $0.phase != .provisional }
                for hIdx in htfConfirmed.indices {
                    let hBox = htfConfirmed[hIdx]
                    let isLatestH = hIdx == htfConfirmed.count - 1
                    let hActive = isLatestH && hBox.isActive(at: rightTime)
                    let hNextReady: Double = isLatestH ? rightTime : htfConfirmed[hIdx + 1].readyTime
                    let hEnd = min(hBox.invalidatedAt ?? hNextReady, hNextReady, rightTime)
                    guard hEnd >= leftTime && hBox.readyTime <= rightTime else { continue }
                    let hx0 = max(plot.minX, mapper.x(atTime: hBox.readyTime))
                    let hx1 = min(plot.maxX, mapper.x(atTime: hEnd))
                    guard hx1 > hx0 + 8 else { continue }
                    let hCol = Color(hex: 0x38BDF8, opacity: hActive ? 0.78 : 0.34)
                    let hW: CGFloat = hActive ? 1.25 : 0.85
                    for (px, tag) in [(hBox.high, "1H高"), (hBox.low, "1H低")] {
                        let y = floor(mapper.y(forPrice: px)) + 0.5
                        guard y >= plot.minY && y <= plot.maxY else { continue }
                        var hp = Path()
                        hp.move(to: CGPoint(x: hx0, y: y))
                        hp.addLine(to: CGPoint(x: hx1, y: y))
                        layer.stroke(hp, with: .color(hCol), style: StrokeStyle(lineWidth: hW, dash: hActive ? [] : [6, 4]))
                        if hx1 - hx0 > 56 {
                            let lx = hx0 + 5
                            let hitsHUD = (lx + 40 > hudRect.minX - 6) && (y <= hudRect.maxY + 14)
                            if !hitsHUD {
                                let txt = Text(tag).font(chartAnnotationFont(9.0, weight: .semibold)).foregroundStyle(hCol.opacity(0.95))
                                layer.draw(txt, at: CGPoint(x: lx, y: y - 2), anchor: .bottomLeading)
                            }
                        }
                        if hActive {
                            tags.append(RayPriceTag(price: px, y: y, color: Color(hex: 0x38BDF8)))
                        }
                    }
                }
            }

            // 2) V7 Structure Ranges (High-contrast solid boundaries; stop cleanly at invalidation to eliminate ghost lines)
            let confirmed = playbookV7Snapshot.ranges.filter { $0.phase != .provisional }
            // Map any active/historical ±1.618 recovery annotations so only the recovery ±1.618 line extends past invalidation.
            var recoveryEndByRange: [String: (endTime: Double, isLong: Bool, isLive: Bool)] = [:]
            for ann in playbookV7Snapshot.annotations where ann.isRecovery {
                let candidateEnd = ann.isLiveRange
                    ? rightTime
                    : ([ann.targetTime, ann.msbEndTime, ann.triggerTime, ann.originTime].compactMap { $0 }.max() ?? ann.originTime)
                if let prev = recoveryEndByRange[ann.rangeKey] {
                    recoveryEndByRange[ann.rangeKey] = (max(prev.endTime, candidateEnd), ann.isLong, prev.isLive || ann.isLiveRange)
                } else {
                    recoveryEndByRange[ann.rangeKey] = (candidateEnd, ann.isLong, ann.isLiveRange)
                }
            }

            for idx in confirmed.indices {
                let box = confirmed[idx]
                let isLatest = idx == confirmed.count - 1
                let active = isLatest && box.isActive(at: rightTime)
                let recoveryInfo = recoveryEndByRange[box.id]
                if !settings.showHistoryRanges && !active && recoveryInfo?.isLive != true { continue }

                let nextReady: Double = isLatest ? rightTime : confirmed[idx + 1].readyTime
                // Stop box boundaries cleanly at `invalidatedAt` (no 50–195h ghost drag across unrelated trend bars).
                let lineEndTime: Double = min(box.invalidatedAt ?? nextReady, nextReady, rightTime)
                let extEndTime: Double = {
                    if let rec = recoveryInfo {
                        return min(max(lineEndTime, rec.endTime), nextReady, rightTime)
                    }
                    return lineEndTime
                }()
                guard max(lineEndTime, extEndTime) >= leftTime && min(box.highTime, box.lowTime) <= rightTime else { continue }

                let boundTint: Color = palette.v19ExtremaLine
                let alpha: Double = active ? 1.0 : (isLatest ? 0.62 : 0.44)
                let boundWidth: CGFloat = active ? (box.tier == .main ? 1.5 : 1.15) : (isLatest ? 1.0 : 0.85)

                func drawBound(_ price: Double, from originT: Double, retestT: Double?, isUpper: Bool) {
                    let y = floor(mapper.y(forPrice: price)) + 0.5
                    guard y >= plot.minY && y <= plot.maxY else { return }
                    let x0 = max(plot.minX, mapper.x(atTime: originT))
                    let x1 = min(plot.maxX, mapper.x(atTime: lineEndTime))
                    guard x1 > x0 else { return }
                    var p = Path()
                    p.move(to: CGPoint(x: x0, y: y))
                    p.addLine(to: CGPoint(x: x1, y: y))
                    layer.stroke(p, with: .color(boundTint.opacity(alpha)), lineWidth: boundWidth)

                    // Origin anchor dot & retest confirmation ring
                    let ox = mapper.x(atTime: originT)
                    if ox >= plot.minX && ox <= plot.maxX {
                        layer.fill(Path(ellipseIn: CGRect(x: ox - 2.4, y: y - 2.4, width: 4.8, height: 4.8)), with: .color(boundTint.opacity(alpha)))
                    }
                    if let rt = retestT {
                        let rx = mapper.x(atTime: rt)
                        if rx >= plot.minX && rx <= plot.maxX {
                            let ring = CGRect(x: rx - 3.3, y: y - 3.3, width: 6.6, height: 6.6)
                            layer.stroke(Path(ellipseIn: ring), with: .color(box.fastConfirmed ? Color(hex: 0x38BDF8).opacity(alpha) : boundTint.opacity(alpha)), lineWidth: 1.35)
                        }
                    }

                    if active {
                        tags.append(RayPriceTag(price: price, y: y, color: boundTint))
                        if box.tier == .sub && x1 - x0 > 64 {
                            let lbl = Text(isUpper ? "子区间高" : "子区间低").font(chartAnnotationFont(9.5, weight: .semibold)).foregroundStyle(boundTint.opacity(0.92))
                            let lx = x0 + 6
                            let ly = isUpper ? (y - 3) : (y + 12)
                            let hitsHUD = (lx + 52 > hudRect.minX - 6) && (ly - 12 <= hudRect.maxY + 6)
                            if !hitsHUD && lx + 52 < plot.maxX - 72 {
                                layer.draw(lbl, at: CGPoint(x: lx, y: ly), anchor: .bottomLeading)
                            }
                        }
                    }
                }

                drawBound(box.high, from: box.highTime, retestT: box.highRetestTime, isUpper: true)
                drawBound(box.low, from: box.lowTime, retestT: box.lowRetestTime, isUpper: false)

                // Optional Body boundary hairlines on active Main range (disabled by default for visual clarity)
                if settings.showBodyBounds && active && box.tier == .main {
                    let x0 = max(plot.minX, mapper.x(atTime: box.readyTime))
                    let x1 = min(plot.maxX, mapper.x(atTime: lineEndTime))
                    if x1 > x0 {
                        for bodyPx in [box.bodyHigh, box.bodyLow] {
                            let y = floor(mapper.y(forPrice: bodyPx)) + 0.5
                            guard y >= plot.minY && y <= plot.maxY else { continue }
                            var bp = Path()
                            bp.move(to: CGPoint(x: x0, y: y))
                            bp.addLine(to: CGPoint(x: x1, y: y))
                            layer.stroke(bp, with: .color(boundTint.opacity(0.38)), lineWidth: 0.75)
                        }
                    }
                }

                // Midpoint (the single clean dashed line) & ±1.618 high-contrast solid extensions (stopped at invalidation)
                let readyX = max(plot.minX, mapper.x(atTime: box.readyTime))
                let endX = min(plot.maxX, mapper.x(atTime: lineEndTime))
                let extX = min(plot.maxX, mapper.x(atTime: extEndTime))
                if endX > readyX, settings.showMidpoint && active {
                    let ym = floor(mapper.y(forPrice: box.midpoint)) + 0.5
                    if ym >= plot.minY && ym <= plot.maxY {
                        var mp = Path()
                        mp.move(to: CGPoint(x: readyX, y: ym))
                        mp.addLine(to: CGPoint(x: endX, y: ym))
                        layer.stroke(mp, with: .color(palette.midpointLine.opacity(0.90)), style: StrokeStyle(lineWidth: 1.0, dash: [5, 4]))
                        tags.append(RayPriceTag(price: box.midpoint, y: ym, color: palette.midpointLine))
                    }
                }
                if extX > readyX, settings.showExtensions {
                    let isMain = box.tier == .main
                    let liveExt = active || (recoveryInfo?.isLive == true)
                    let upCol = TerminalPalette.dark.monday1618Upper.opacity(liveExt ? (isMain ? 0.96 : 0.78) : 0.36)
                    let dnCol = TerminalPalette.dark.monday1618Lower.opacity(liveExt ? (isMain ? 0.96 : 0.78) : 0.36)
                    let extWidth: CGFloat = liveExt ? (isMain ? 1.35 : 1.05) : 0.9
                    for (isUpperExt, px, col, baseCol) in [
                        (true, box.upper1618, upCol, TerminalPalette.dark.monday1618Upper),
                        (false, box.lower1618, dnCol, TerminalPalette.dark.monday1618Lower)
                    ] {
                        let segEndX: CGFloat = {
                            if let rec = recoveryInfo, (rec.isLong != isUpperExt) { return extX }
                            return endX
                        }()
                        guard segEndX > readyX else { continue }
                        let y = floor(mapper.y(forPrice: px)) + 0.5
                        guard y >= plot.minY && y <= plot.maxY else { continue }
                        var ep = Path()
                        ep.move(to: CGPoint(x: readyX, y: y))
                        ep.addLine(to: CGPoint(x: segEndX, y: y))
                        layer.stroke(ep, with: .color(col), lineWidth: extWidth)
                        if active || (recoveryInfo?.isLive == true && recoveryInfo?.isLong != isUpperExt) {
                            tags.append(RayPriceTag(price: px, y: y, color: baseCol))
                        }
                    }
                }
            }
        }
        return tags
    }

    /// Model annotations pass with unified collision avoidance across FVG, MSB/Break, Triggers, and Pills.
    func drawPlaybookV7Annotations(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper) {
        guard isV7CanvasActive else { return }
        let annotations = playbookV7Snapshot.annotations
        guard !annotations.isEmpty else { return }
        let settings = indicatorSettings.playbookV7
        let plot = mapper.plot
        let showTextLabels = controller.spacing >= 2.2
        let pillBg = palette.darkCanvas ? Color(hex: 0x0A141E, opacity: 0.92) : palette.canvasBg.opacity(0.95)
        let msbCoral = Color(hex: 0xE08963)
        let headerH: CGFloat = config.wrappedValue.indicatorsExpanded ? 74 : 44

        // Unified collision pool: HUD + Legend + FVG labels + MSB/Break labels + Pills all avoid each other!
        var placedRects: [CGRect] = [
            CGRect(x: plot.minX, y: plot.minY, width: 430, height: headerH),
            CGRect(x: plot.maxX - 432, y: plot.minY, width: 432, height: config.wrappedValue.playbookHudCollapsed ? 52 : 198)
        ]

        func reserveRect(_ candidate: CGRect, fallbackOffsets: [(CGFloat, CGFloat)] = [], allowOverlap: Bool = true) -> CGRect? {
            let options = [(CGFloat(0), CGFloat(0))] + fallbackOffsets
            var best: CGRect?
            var bestPen = CGFloat.greatestFiniteMagnitude
            for (dx, dy) in options {
                let r = candidate.offsetBy(dx: dx, dy: dy)
                var pen: CGFloat = 0
                if r.minX < plot.minX + 4 { pen += (plot.minX + 4 - r.minX) * 5 }
                if r.maxX > plot.maxX - 4 { pen += (r.maxX - (plot.maxX - 4)) * 5 }
                if r.minY < plot.minY + 6 { pen += (plot.minY + 6 - r.minY) * 5 }
                if r.maxY > plot.maxY - 6 { pen += (r.maxY - (plot.maxY - 6)) * 5 }
                for prev in placedRects {
                    let inter = r.intersection(prev.insetBy(dx: -3, dy: -2))
                    if !inter.isNull { pen += inter.width * inter.height + 800 }
                }
                if pen < bestPen {
                    bestPen = pen
                    best = r
                }
                if pen == 0 { break }
            }
            if !allowOverlap && bestPen >= 700 { return nil }
            guard let chosen = best else { return nil }
            let clamped = CGRect(
                x: min(max(chosen.minX, plot.minX + 4), max(plot.minX + 4, plot.maxX - chosen.width - 4)),
                y: min(max(chosen.minY, plot.minY + 6), max(plot.minY + 6, plot.maxY - chosen.height - 6)),
                width: chosen.width,
                height: chosen.height
            )
            placedRects.append(clamped)
            return clamped
        }

        func drawPill(in gctx: inout GraphicsContext, text: String, anchor: CGPoint, preferAbove: Bool, color: Color, bold: Bool, optional: Bool = false) {
            guard showTextLabels, anchor.x >= plot.minX && anchor.x <= plot.maxX else { return }
            let font = chartPrimaryAnnotationFont(weight: bold ? .semibold : .medium, design: .monospaced)
            let resolved = gctx.resolve(Text(text).font(font).foregroundStyle(color))
            let sz = resolved.measure(in: CGSize(width: 320, height: 22))
            let pw = sz.width + 12
            let ph = sz.height + 6
            let dyBase: CGFloat = preferAbove ? -26 : 26
            let base = CGRect(x: anchor.x + 14, y: anchor.y + dyBase - ph * 0.5, width: pw, height: ph)
            let offsets: [(CGFloat, CGFloat)] = [
                (-pw - 28, 0),
                (-pw * 0.5 - 14, preferAbove ? -16 : 16),
                (14, preferAbove ? -26 : 26),
                (-pw - 36, preferAbove ? -26 : 26),
                (0, -dyBase * 2),
                (-pw - 28, -dyBase * 2),
                (18, preferAbove ? -48 : 48),
                (-pw - 42, preferAbove ? -48 : 48),
                (0, headerH + 12),
                (-pw - 24, headerH + 12)
            ]
            guard let finalRect = reserveRect(base, fallbackOffsets: offsets, allowOverlap: !optional) else { return }
            let targetPt = CGPoint(
                x: min(max(anchor.x, finalRect.minX), finalRect.maxX),
                y: min(max(anchor.y, finalRect.minY), finalRect.maxY)
            )
            var conn = Path()
            conn.move(to: anchor)
            conn.addLine(to: targetPt)
            gctx.stroke(conn, with: .color(color.opacity(0.65)), lineWidth: 1.0)
            let rr = Path(roundedRect: finalRect, cornerRadius: 4)
            gctx.fill(rr, with: .color(pillBg))
            gctx.stroke(rr, with: .color(color.opacity(0.84)), lineWidth: 0.9)
            gctx.draw(resolved, at: CGPoint(x: finalRect.midX, y: finalRect.midY), anchor: .center)
        }

        func drawFVGBox(in gctx: inout GraphicsContext, box: PlaybookV7FVGBox, alphaScale: Double) {
            let fx0 = mapper.x(atTime: box.startTime)
            let fx1 = max(fx0 + 24, mapper.x(atTime: box.endTime))
            let fyTop = mapper.y(forPrice: box.high)
            let fyBot = mapper.y(forPrice: box.low)
            let h = abs(fyBot - fyTop)
            guard h >= 5.0 else { return }
            let rect = CGRect(x: fx0, y: min(fyTop, fyBot), width: fx1 - fx0, height: h)
            guard rect.maxX >= plot.minX && rect.minX <= plot.maxX else { return }

            let isDisp = box.kind == .displacement
            let fillCol: Color = isDisp
                ? (box.isBullish ? Color(hex: 0x10B981, opacity: 0.13 * alphaScale) : Color(hex: 0xF43F5E, opacity: 0.13 * alphaScale))
                : (box.isBullish ? Color(hex: 0xA78BFA, opacity: 0.12 * alphaScale) : Color(hex: 0xF59E0B, opacity: 0.12 * alphaScale))
            let edgeCol: Color = isDisp
                ? (box.isBullish ? Color(hex: 0x34D399, opacity: 0.65 * alphaScale) : Color(hex: 0xFB7185, opacity: 0.65 * alphaScale))
                : (box.isBullish ? Color(hex: 0xA78BFA, opacity: 0.58 * alphaScale) : Color(hex: 0xF59E0B, opacity: 0.58 * alphaScale))
            let inkCol: Color = isDisp
                ? (box.isBullish ? Color(hex: 0x6EE7B7) : Color(hex: 0xFDA4AF))
                : (box.isBullish ? Color(hex: 0xDDD6FE) : Color(hex: 0xFDE68A))

            gctx.fill(Path(rect), with: .color(fillCol))
            gctx.stroke(Path(rect), with: .color(edgeCol), lineWidth: 0.9)

            if showTextLabels && rect.width >= 38 && rect.height >= 12 {
                let tag = (isDisp ? "Disp-FVG" : "Pre-FVG") + (box.isBullish ? " ↑" : " ↓")
                let resolved = gctx.resolve(Text(tag).font(chartAnnotationFont(9.5, weight: .semibold, design: .monospaced)).foregroundStyle(inkCol.opacity(0.92 * alphaScale)))
                let sz = resolved.measure(in: CGSize(width: 110, height: 14))
                let tx = min(rect.maxX - sz.width - 4, plot.maxX - sz.width - 4)
                let cand = CGRect(x: max(rect.minX + 2, tx), y: rect.minY + 2, width: sz.width + 4, height: sz.height + 2)
                if let placed = reserveRect(cand, fallbackOffsets: [(0, rect.height - sz.height - 4), (0, -14)], allowOverlap: false) {
                    gctx.draw(resolved, at: CGPoint(x: placed.midX, y: placed.midY), anchor: .center)
                }
            }
        }

        func drawDiamond(in gctx: inout GraphicsContext, at pt: CGPoint, color: Color) {
            func path(_ r: CGFloat) -> Path {
                var p = Path()
                p.move(to: CGPoint(x: pt.x, y: pt.y - r))
                p.addLine(to: CGPoint(x: pt.x + r, y: pt.y))
                p.addLine(to: CGPoint(x: pt.x, y: pt.y + r))
                p.addLine(to: CGPoint(x: pt.x - r, y: pt.y))
                p.closeSubpath()
                return p
            }
            gctx.fill(path(8.5), with: .color(color.opacity(0.24)))
            gctx.fill(path(4.8), with: .color(color))
            gctx.stroke(path(4.8), with: .color(palette.canvasBg), lineWidth: 1.0)
        }

        func drawDot(in gctx: inout GraphicsContext, at pt: CGPoint, color: Color, subtle: Bool = false) {
            let r: CGFloat = subtle ? 2.8 : 3.4
            if !subtle {
                gctx.fill(Path(ellipseIn: CGRect(x: pt.x - 6.5, y: pt.y - 6.5, width: 13, height: 13)), with: .color(color.opacity(0.22)))
            }
            let inner = Path(ellipseIn: CGRect(x: pt.x - r, y: pt.y - r, width: r * 2, height: r * 2))
            gctx.fill(inner, with: .color(color))
            gctx.stroke(inner, with: .color(palette.canvasBg), lineWidth: 0.8)
        }

        func fmtRulerPx(_ p: Double) -> String {
            if p >= 10_000 { return String(format: "%.0f", p) }
            if p >= 100 { return String(format: "%.2f", p) }
            if p >= 1 { return String(format: "%.3f", p) }
            return String(format: "%.5f", p)
        }

        // Only draw full SL / 2R / 3R boxes on the most recent 3 visible validated setups (keeps historical chart crisp)
        let rulerEligibleIDs: Set<String> = {
            guard settings.showRiskRewardRuler else { return [] }
            let visibleValidated = annotations.filter { ann in
                guard ann.isValidatedEdge, ann.entryPrice != nil, ann.stopLossPrice != nil, ann.target2RPrice != nil else { return false }
                let xT = mapper.x(atTime: ann.triggerTime ?? ann.originTime)
                return xT >= plot.minX - 160 && xT <= plot.maxX + 120
            }
            return Set(visibleValidated.suffix(3).map(\.id))
        }()

        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))

            for ann in annotations {
                if !settings.showHistoryRanges && !ann.isLiveRange { continue }
                let xOrigin = mapper.x(atTime: ann.originTime)
                let rightBound = [ann.targetTime, ann.msbEndTime, ann.zoneEndTime, ann.triggerTime]
                    .compactMap { $0 }.max() ?? (ann.originTime + 24 * 3600)
                let xRight = mapper.x(atTime: rightBound)
                if max(xOrigin, xRight) < plot.minX - 180 || min(xOrigin, xRight) > plot.maxX + 180 { continue }

                let alphaScale: Double = ann.isInvalidated ? 0.62 : (ann.stage == .quietWatch ? 0.55 : 1.0)
                let accent = v7AccentColor(kind: ann.kind, isLong: ann.isLong, stage: ann.stage)
                let showBoxes = (ann.isLiveRange && !ann.isInvalidated) || settings.showHistoryZones

                // 0) Empirically validated setup Risk/Reward Ruler (Entry -> SL / 2R / 3R)
                if rulerEligibleIDs.contains(ann.id),
                   let tTrig = ann.triggerTime,
                   let entryPx = ann.entryPrice,
                   let slPx = ann.stopLossPrice,
                   let t2Px = ann.target2RPrice {
                    let rx0 = mapper.x(atTime: tTrig)
                    let desiredEndT = tTrig + 20.0 * activePeriod.seconds
                    let rawW = mapper.x(atTime: desiredEndT) - rx0
                    let rulerW = min(max(rawW, 74), 156)
                    let rx1 = min(plot.maxX - 4, rx0 + rulerW)
                    if rx1 > rx0 + 24 {
                        let yEntry = mapper.y(forPrice: entryPx)
                        let ySL = mapper.y(forPrice: slPx)
                        let y2R = mapper.y(forPrice: t2Px)
                        let y3R = ann.target3RPrice.map { mapper.y(forPrice: $0) }

                        // Risk band (Entry -> SL)
                        let riskRect = CGRect(x: rx0, y: min(yEntry, ySL), width: rx1 - rx0, height: max(2, abs(ySL - yEntry)))
                        layer.fill(Path(riskRect), with: .color(Color(hex: 0xF05265, opacity: 0.11)))
                        // Reward band (Entry -> 3R or 2R)
                        let topRewardY = y3R ?? y2R
                        let rewRect = CGRect(x: rx0, y: min(yEntry, topRewardY), width: rx1 - rx0, height: max(2, abs(topRewardY - yEntry)))
                        layer.fill(Path(rewRect), with: .color(Color(hex: 0x34D399, opacity: 0.085)))

                        func drawRulerLine(_ yVal: CGFloat, color: Color, label: String, dashed: Bool = false) {
                            guard yVal >= plot.minY + 4 && yVal <= plot.maxY - 4 else { return }
                            let yy = floor(yVal) + 0.5
                            var p = Path()
                            p.move(to: CGPoint(x: rx0, y: yy))
                            p.addLine(to: CGPoint(x: rx1, y: yy))
                            layer.stroke(p, with: .color(color), style: StrokeStyle(lineWidth: 1.05, dash: dashed ? [4, 3] : []))
                            if showTextLabels {
                                let rTxt = layer.resolve(Text(label).font(chartAnnotationFont(8.8, weight: .semibold, design: .monospaced)).foregroundStyle(color))
                                let sz = rTxt.measure(in: CGSize(width: 140, height: 13))
                                let cand = CGRect(x: rx1 - sz.width - 3, y: yy - sz.height - 1, width: sz.width + 4, height: sz.height + 2)
                                if let placed = reserveRect(cand, fallbackOffsets: [(0, sz.height + 3)], allowOverlap: false) {
                                    layer.fill(Path(roundedRect: placed, cornerRadius: 2.5), with: .color(pillBg.opacity(0.84)))
                                    layer.draw(rTxt, at: CGPoint(x: placed.midX, y: placed.midY), anchor: .center)
                                }
                            }
                        }

                        let slPctStr = ann.riskPct.map { String(format: " (-%.2f%%)", $0) } ?? ""
                        drawRulerLine(ySL, color: Color(hex: 0xF05265, opacity: 0.92), label: "SL \(fmtRulerPx(slPx))\(slPctStr)")
                        if let t1Px = ann.target1RPrice {
                            let y1R = mapper.y(forPrice: t1Px)
                            drawRulerLine(y1R, color: Color(hex: 0xF5B74F, opacity: 0.92), label: "1R保本 \(fmtRulerPx(t1Px))", dashed: true)
                        }
                        drawRulerLine(y2R, color: Color(hex: 0x34D399, opacity: 0.90), label: "2R \(fmtRulerPx(t2Px))", dashed: ann.target3RPrice != nil)
                        if let y3 = y3R, let t3Px = ann.target3RPrice {
                            drawRulerLine(y3, color: Color(hex: 0x22D3EE, opacity: 0.90), label: "3R \(fmtRulerPx(t3Px))")
                        }
                    }
                }

                // 1) Compact FVG: only expanded on active/live setups (or when showHistoryZones is on), at most 1 key FVG
                if showBoxes {
                    if settings.showDisplacementFVG, let disp = ann.displacementFVG {
                        drawFVGBox(in: &layer, box: disp, alphaScale: alphaScale)
                    } else if settings.showPreSweepFVG, let pre = ann.preSweepFVG {
                        drawFVGBox(in: &layer, box: pre, alphaScale: alphaScale)
                    }
                }

                // 2) Compact Order Block / Supply-Demand Zone (active setups by default; historical charts stay clean)
                if showBoxes,
                   let zt0 = ann.zoneStartTime, let zt1 = ann.zoneEndTime,
                   let zlo = ann.zoneLow, let zhi = ann.zoneHigh {
                    let zx0 = mapper.x(atTime: zt0)
                    let zx1 = max(zx0 + 24, mapper.x(atTime: zt1))
                    let zyTop = mapper.y(forPrice: zhi)
                    let zyBot = mapper.y(forPrice: zlo)
                    let zRect = CGRect(x: zx0, y: min(zyTop, zyBot), width: zx1 - zx0, height: max(10, abs(zyBot - zyTop)))
                    let zFill = ann.isDemandZone ? Color(hex: 0x218B76, opacity: 0.14 * alphaScale) : Color(hex: 0xA84152, opacity: 0.14 * alphaScale)
                    let zEdge = ann.isDemandZone ? Color(hex: 0x37B59A, opacity: 0.46 * alphaScale) : Color(hex: 0xD45C6F, opacity: 0.46 * alphaScale)
                    layer.fill(Path(zRect), with: .color(zFill))
                    layer.stroke(Path(zRect), with: .color(zEdge), lineWidth: 0.85)
                    if showTextLabels, let zLbl = ann.zoneLabel, zRect.width >= 54 && zRect.height >= 14 {
                        let ink = ann.isDemandZone ? Color(hex: 0xA7E8D8) : Color(hex: 0xF5A8B4)
                        let rTxt = layer.resolve(Text(zLbl).font(chartAnnotationFont(9.0, weight: .medium)).foregroundStyle(ink.opacity(0.80 * alphaScale)))
                        let zSz = rTxt.measure(in: CGSize(width: 100, height: 14))
                        let zCand = CGRect(x: zRect.minX + 4, y: zRect.maxY - zSz.height - 2, width: zSz.width + 4, height: zSz.height + 2)
                        if let zPlaced = reserveRect(zCand, fallbackOffsets: [(0, -(zRect.height - zSz.height - 4))], allowOverlap: false) {
                            layer.draw(rTxt, at: CGPoint(x: zPlaced.midX, y: zPlaced.midY), anchor: .center)
                        }
                    }
                }

                // 3) MSB / Break Segment with Collision-Free Label
                if let mt0 = ann.msbStartTime, let mt1 = ann.msbEndTime, let mp = ann.msbPrice {
                    let mx0 = mapper.x(atTime: mt0)
                    let mx1 = max(mx0 + 26, mapper.x(atTime: mt1))
                    let my = mapper.y(forPrice: mp)
                    var seg = Path()
                    seg.move(to: CGPoint(x: mx0, y: my))
                    seg.addLine(to: CGPoint(x: mx1, y: my))
                    let segCol = (ann.is15mMSB ? Color(hex: 0x38BDF8) : (ann.stage == .trap ? Color(hex: 0xF05265) : msbCoral)).opacity(alphaScale)
                    layer.stroke(seg, with: .color(segCol), style: StrokeStyle(lineWidth: 1.65, dash: ann.msbDashed ? [5, 4] : []))
                    if showTextLabels, let mLbl = ann.msbLabel {
                        let mTxt = layer.resolve(Text(mLbl).font(chartAnnotationFont(10, weight: .semibold, design: .monospaced)).foregroundStyle(segCol))
                        let mSz = mTxt.measure(in: CGSize(width: 210, height: 18))
                        let prefX = (mx0 - mSz.width - 8 >= plot.minX + 4) ? (mx0 - mSz.width - 8) : (mx1 + 6)
                        let cand = CGRect(x: prefX - 3, y: my - mSz.height * 0.5 - 2, width: mSz.width + 6, height: mSz.height + 4)
                        if let placed = reserveRect(
                            cand,
                            fallbackOffsets: [(0, -18), (0, 18), (0, headerH + 14), (-120, 0), (-190, 0), (mx1 - prefX + 6, 0), (mx1 - prefX + 6, -18)],
                            allowOverlap: false
                        ) {
                            layer.fill(Path(roundedRect: placed, cornerRadius: 3), with: .color(pillBg.opacity(0.90)))
                            layer.draw(mTxt, at: CGPoint(x: placed.midX, y: placed.midY), anchor: .center)
                        }
                    }
                }

                // 4) Clear separation of Defense Origin (Dot) vs Causal Confirmation Trigger (Diamond)
                let origPt = CGPoint(x: xOrigin, y: mapper.y(forPrice: ann.originPrice))
                let trigPt: CGPoint? = ann.triggerTime.flatMap { t in
                    ann.triggerPrice.map { CGPoint(x: mapper.x(atTime: t), y: mapper.y(forPrice: $0)) }
                }
                let retPt: CGPoint? = ann.retestTime.flatMap { t in
                    ann.retestPrice.map { CGPoint(x: mapper.x(atTime: t), y: mapper.y(forPrice: $0)) }
                }
                let targPt: CGPoint? = ann.targetTime.flatMap { t in
                    ann.targetPrice.map { CGPoint(x: mapper.x(atTime: t), y: mapper.y(forPrice: $0)) }
                }

                // Dashed directional arrow starts strictly from causal trigger/retest (never retroactively from origin!)
                if let tp = targPt, let startPt = retPt ?? trigPt, !ann.isInvalidated {
                    let dx = tp.x - startPt.x
                    let dy = tp.y - startPt.y
                    if hypot(dx, dy) > 16 {
                        var line = Path()
                        line.move(to: startPt)
                        line.addLine(to: tp)
                        layer.stroke(line, with: .color(accent.opacity(0.80)), style: StrokeStyle(lineWidth: 1.4, dash: [6, 4]))
                        let ang = atan2(dy, dx)
                        var head = Path()
                        head.move(to: tp)
                        head.addLine(to: CGPoint(x: tp.x - 8 * cos(ang - 0.44), y: tp.y - 8 * sin(ang - 0.44)))
                        head.addLine(to: CGPoint(x: tp.x - 8 * cos(ang + 0.44), y: tp.y - 8 * sin(ang + 0.44)))
                        head.closeSubpath()
                        layer.fill(head, with: .color(accent.opacity(0.90)))
                    }
                }

                // Defense / sweep origin dot
                let usesTriggerAsPrimary = (ann.kind == .m3a || ann.kind == .m3b || ann.kind == .m4a || ann.kind == .m4c || ann.kind == .tl4hBreak || ann.kind == .htfSniper || ann.kind == .stretchMR) && trigPt != nil
                drawDot(in: &layer, at: origPt, color: accent, subtle: usesTriggerAsPrimary)
                if !usesTriggerAsPrimary {
                    drawPill(in: &layer, text: ann.originLabel, anchor: origPt, preferAbove: !ann.isLong, color: accent, bold: true)
                }

                // Causal confirmation trigger diamond (primary label for M3/M4, icon-only for M1/M2 to avoid clutter)
                if let tp = trigPt {
                    drawDiamond(in: &layer, at: tp, color: accent)
                    if let tLbl = ann.triggerLabel, usesTriggerAsPrimary {
                        drawPill(in: &layer, text: tLbl, anchor: tp, preferAbove: !ann.isLong, color: accent, bold: true)
                    }
                }

                if let rp = retPt, let rLbl = ann.retestLabel {
                    drawDot(in: &layer, at: rp, color: ann.isLong ? Color(hex: 0x34D399) : Color(hex: 0xF05265))
                    drawPill(in: &layer, text: rLbl, anchor: rp, preferAbove: !ann.isLong, color: ann.isLong ? Color(hex: 0x34D399) : Color(hex: 0xF05265), bold: false, optional: true)
                }

                if let tp = targPt, let tLbl = ann.targetLabel, !ann.isInvalidated {
                    drawDot(in: &layer, at: tp, color: accent, subtle: true)
                    drawPill(in: &layer, text: tLbl, anchor: tp, preferAbove: ann.isLong, color: accent, bold: false, optional: true)
                }
            }
        }
    }

    // MARK: - Top-Right V7.0 All-in-One Collapsible Radar HUD

    @ViewBuilder
    func playbookV7LiveRadarHUD(radar: PlaybookV7LiveRadar) -> some View {
        let accentCol = v7AccentColor(kind: radar.kind, isLong: radar.isLong ?? true, stage: radar.stage)
        let hudBg = palette.darkCanvas ? Color(hex: 0x0A141E, opacity: 0.92) : palette.canvasBg.opacity(0.95)
        let hudBorder: Color = radar.stage == .trap
            ? Color(hex: 0xF05265, opacity: 0.55)
            : (palette.darkCanvas ? Color(hex: 0x1D3042) : palette.canvasHairline)
        let collapsed = config.wrappedValue.playbookHudCollapsed

        if collapsed {
            Button {
                withAnimation(.easeOut(duration: 0.14)) {
                    config.wrappedValue.playbookHudCollapsed = false
                }
            } label: {
                HStack(spacing: 6) {
                    Text("V7.0")
                        .font(chartAnnotationFont(9.5, weight: .bold, design: .monospaced))
                        .foregroundStyle(Color(hex: 0x38BDF8))
                        .padding(.horizontal, 4.5)
                        .padding(.vertical, 1)
                        .background(Color(hex: 0x38BDF8, opacity: 0.16))
                        .clipShape(RoundedRectangle(cornerRadius: 3))
                    Circle().fill(accentCol).frame(width: 6.5, height: 6.5)
                    Text(radar.badgeText)
                        .font(chartPrimaryAnnotationFont(weight: .semibold))
                        .foregroundStyle(accentCol)
                    Text("· \(radar.stage.rawValue)")
                        .font(chartAnnotationFont(10.5, weight: .medium))
                        .foregroundStyle(palette.canvasTextSecondary)
                    Image(systemName: "chevron.down")
                        .font(chartAnnotationFont(9, weight: .semibold))
                        .foregroundStyle(palette.canvasTextMuted)
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 6)
                .background(hudBg)
                .overlay(RoundedRectangle(cornerRadius: 6).stroke(hudBorder, lineWidth: 1))
                .clipShape(RoundedRectangle(cornerRadius: 6))
                .shadow(color: Color.black.opacity(0.22), radius: 8, y: 2)
            }
            .buttonStyle(.plain)
            .help("展开 V7.0 全合一剧本雷达")
        } else {
            VStack(alignment: .leading, spacing: 5.5) {
                HStack(spacing: 5) {
                    Text("V7.0")
                        .font(chartAnnotationFont(9.5, weight: .bold, design: .monospaced))
                        .foregroundStyle(Color(hex: 0x38BDF8))
                        .padding(.horizontal, 4.5)
                        .padding(.vertical, 2)
                        .background(Color(hex: 0x38BDF8, opacity: 0.16))
                        .overlay(RoundedRectangle(cornerRadius: 3.5).stroke(Color(hex: 0x38BDF8, opacity: 0.45), lineWidth: 0.7))
                        .clipShape(RoundedRectangle(cornerRadius: 3.5))

                    Text(radar.badgeText)
                        .font(chartAnnotationFont(10.5, weight: .semibold))
                        .foregroundStyle(accentCol)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(accentCol.opacity(0.14))
                        .overlay(RoundedRectangle(cornerRadius: 4).stroke(accentCol.opacity(0.50), lineWidth: 0.8))
                        .clipShape(RoundedRectangle(cornerRadius: 4))

                    Text(radar.timeframeLabel)
                        .font(chartAnnotationFont(10, weight: .medium))
                        .foregroundStyle(palette.canvasTextMuted)

                    Spacer(minLength: 4)

                    Button {
                        withAnimation(.easeOut(duration: 0.14)) {
                            config.wrappedValue.playbookHudCollapsed = true
                        }
                    } label: {
                        Image(systemName: "chevron.up")
                            .font(chartAnnotationFont(9.5, weight: .semibold))
                            .foregroundStyle(palette.canvasTextMuted)
                            .frame(width: 18, height: 18)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .help("收起 V7.0 雷达")
                }

                Text(radar.headline)
                    .font(chartPrimaryAnnotationFont(weight: .semibold))
                    .foregroundStyle(palette.canvasTextPrimary)
                    .lineLimit(1)

                HStack(spacing: 5) {
                    Text(radar.rangeSummary)
                        .font(chartAnnotationFont(10, weight: .medium))
                        .foregroundStyle(palette.canvasTextSecondary)
                    Text("·")
                        .foregroundStyle(palette.canvasTextMuted)
                    Text(radar.resonanceSummary)
                        .font(chartAnnotationFont(10, weight: .medium))
                        .foregroundStyle(Color(hex: 0x38BDF8))
                }
                .lineLimit(1)

                if let sc = radar.score, !sc.tags.isEmpty {
                    HStack(spacing: 4) {
                        ForEach(Array(sc.tags.prefix(5)), id: \.self) { tag in
                            let tCol: Color = {
                                if tag.contains("共振") { return Color(hex: 0x34D399) }
                                if tag.contains("逆") || tag == "SlowOut" || tag == "退回失效" { return Color(hex: 0xF05265) }
                                if tag.contains("15m") || tag == "TL4H" { return Color(hex: 0x38BDF8) }
                                return Color(hex: 0xF5B74F)
                            }()
                            Text(tag)
                                .font(chartAnnotationFont(9, weight: .semibold, design: .monospaced))
                                .foregroundStyle(tCol)
                                .padding(.horizontal, 4.5)
                                .padding(.vertical, 1)
                                .background(tCol.opacity(0.14))
                                .clipShape(RoundedRectangle(cornerRadius: 3))
                        }
                    }
                }

                Text(radar.triggerDetail)
                    .font(chartAnnotationFont(10, weight: .medium, design: .monospaced))
                    .foregroundStyle(palette.canvasTextSecondary)
                    .lineLimit(1)

                Text(radar.riskTargetDetail)
                    .font(chartAnnotationFont(10, weight: .regular, design: .monospaced))
                    .foregroundStyle(palette.canvasTextMuted)
                    .lineLimit(1)

                if let warn = radar.warningNote {
                    Text(warn)
                        .font(chartAnnotationFont(10, weight: .semibold))
                        .foregroundStyle(Color(hex: 0xF5B74F))
                        .lineLimit(1)
                }
            }
            .padding(.horizontal, 11)
            .padding(.vertical, 9)
            .frame(width: 348, alignment: .leading)
            .background(hudBg)
            .overlay(RoundedRectangle(cornerRadius: 7).stroke(hudBorder, lineWidth: 1))
            .clipShape(RoundedRectangle(cornerRadius: 7))
            .shadow(color: Color.black.opacity(0.24), radius: 10, y: 3)
        }
    }
}

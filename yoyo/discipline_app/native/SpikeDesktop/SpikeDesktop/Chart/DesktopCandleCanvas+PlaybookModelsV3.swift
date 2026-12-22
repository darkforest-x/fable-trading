import SwiftUI

extension DesktopCandleCanvas {
    // MARK: - SPIKE Playbook V3.0 Independent Canvas Overlay (Causal 2/2 Swing MSB + Outer SD + 30% Deep Retest)

    private func playbookV3AccentColor(kind: PlaybookModelKind, isLong: Bool, stage: PlaybookLiveStage) -> Color {
        if stage == .trap {
            return Color(hex: 0xF05265)
        }
        if stage == .invalidated {
            return isLong ? Color(hex: 0x34C796, opacity: 0.84) : Color(hex: 0xE05A6D, opacity: 0.84)
        }
        switch kind {
        case .m2a:
            return Color(hex: 0x38BDF8)
        case .m2d:
            return Color(hex: 0xF05265)
        case .m4a, .m4b:
            return Color(hex: 0xF5B74F)
        case .m1a, .m1c, .m3a:
            return Color(hex: 0x34C796)
        case .m1b, .m1d, .m3b:
            return Color(hex: 0xE05A6D)
        case .none:
            return isLong ? Color(hex: 0x34C796) : Color(hex: 0xE05A6D)
        }
    }

    private func playbookV3GradeColor(_ grade: String) -> Color {
        switch grade {
        case "S": return Color(hex: 0xF5B74F)
        case "A": return Color(hex: 0x34D399)
        case "B": return Color(hex: 0x38BDF8)
        default: return palette.canvasTextSecondary
        }
    }

    func drawPlaybookModelsV3(
        ctx: inout GraphicsContext,
        snapshot: PlaybookModelV3Snapshot,
        settings: PlaybookV3Settings,
        mapper: ChartCoordinateMapper
    ) {
        guard !snapshot.annotations.isEmpty else { return }
        let plot = mapper.plot
        let showTextLabels = controller.spacing >= 2.2
        let amberColor = Color(hex: 0xEAB354)
        let msbCoral = Color(hex: 0xE08963)
        let longGreen = Color(hex: 0x34D399)
        let shortCoral = Color(hex: 0xF05265)
        let pillBg = palette.darkCanvas ? Color(hex: 0x0A141E, opacity: 0.92) : palette.canvasBg.opacity(0.94)

        let structural = snapshot.rangeScope == .structure
        let structureStyle = indicatorSettings.structureRange
        var placedRects: [CGRect] = []

        func drawPill(
            in gctx: inout GraphicsContext,
            text: String,
            anchor: CGPoint,
            preferAbove: Bool,
            color: Color,
            bold: Bool = false,
            offsetX: CGFloat = 20
        ) {
            guard showTextLabels else { return }
            // Do not clamp off-screen historical markers over the chart legend.
            if structural && (anchor.x < plot.minX || anchor.x > plot.maxX) { return }
            let font = chartPrimaryAnnotationFont(weight: bold ? .semibold : .medium, design: .monospaced)
            let resolved = gctx.resolve(Text(text).font(font).foregroundStyle(color))
            let sz = resolved.measure(in: CGSize(width: 420, height: 24))
            let pw = sz.width + 12
            let ph = sz.height + 6

            let dyBase: CGFloat = preferAbove ? -28 : 28
            let candidates: [(CGFloat, CGFloat)] = [
                (offsetX, dyBase),
                (-offsetX - pw, dyBase),
                (-pw * 0.5, dyBase * 1.15),
                (offsetX + 12, dyBase * 1.65),
                (-offsetX - pw - 12, dyBase * 1.65),
                (offsetX, -dyBase),
            ]

            var bestRect = CGRect(x: anchor.x + offsetX, y: anchor.y + dyBase - ph * 0.5, width: pw, height: ph)
            var bestPenalty = CGFloat.greatestFiniteMagnitude

            for (dx, dy) in candidates {
                let r = CGRect(x: anchor.x + dx, y: anchor.y + dy - ph * 0.5, width: pw, height: ph)
                var pen: CGFloat = 0
                if r.minX < plot.minX + 6 { pen += (plot.minX + 6 - r.minX) * 4 }
                if r.maxX > plot.maxX - 6 { pen += (r.maxX - (plot.maxX - 6)) * 4 }
                if r.minY < plot.minY + 38 { pen += (plot.minY + 38 - r.minY) * 4 }
                if r.maxY > plot.maxY - 8 { pen += (r.maxY - (plot.maxY - 8)) * 4 }
                for prev in placedRects {
                    let inter = r.intersection(prev.insetBy(dx: -3, dy: -3))
                    if !inter.isNull {
                        pen += inter.width * inter.height + 600
                    }
                }
                if pen < bestPenalty {
                    bestPenalty = pen
                    bestRect = r
                }
            }

            let cx = min(max(bestRect.minX, plot.minX + 4), max(plot.minX + 4, plot.maxX - pw - 4))
            let cy = min(max(bestRect.minY, plot.minY + 34), max(plot.minY + 34, plot.maxY - ph - 6))
            let finalRect = CGRect(x: cx, y: cy, width: pw, height: ph)
            placedRects.append(finalRect)

            let targetPt = CGPoint(
                x: min(max(anchor.x, finalRect.minX), finalRect.maxX),
                y: min(max(anchor.y, finalRect.minY), finalRect.maxY)
            )
            var conn = Path()
            conn.move(to: anchor)
            conn.addLine(to: targetPt)
            gctx.stroke(conn, with: .color(color.opacity(0.68)), lineWidth: 1.0)

            let rr = Path(roundedRect: finalRect, cornerRadius: 4)
            gctx.fill(rr, with: .color(pillBg))
            gctx.stroke(rr, with: .color(color.opacity(0.84)), lineWidth: 0.9)
            gctx.draw(resolved, at: CGPoint(x: finalRect.midX, y: finalRect.midY), anchor: .center)
        }

        func drawHaloDot(in gctx: inout GraphicsContext, at pt: CGPoint, color: Color) {
            let outer = CGRect(x: pt.x - 7, y: pt.y - 7, width: 14, height: 14)
            let inner = CGRect(x: pt.x - 3.2, y: pt.y - 3.2, width: 6.4, height: 6.4)
            gctx.fill(Path(ellipseIn: outer), with: .color(color.opacity(0.24)))
            gctx.fill(Path(ellipseIn: inner), with: .color(color))
            gctx.stroke(Path(ellipseIn: inner), with: .color(palette.canvasBg), lineWidth: 0.8)
        }

        func drawDiamondTrigger(in gctx: inout GraphicsContext, at pt: CGPoint, color: Color) {
            func diamond(_ r: CGFloat) -> Path {
                var p = Path()
                p.move(to: CGPoint(x: pt.x, y: pt.y - r))
                p.addLine(to: CGPoint(x: pt.x + r, y: pt.y))
                p.addLine(to: CGPoint(x: pt.x, y: pt.y + r))
                p.addLine(to: CGPoint(x: pt.x - r, y: pt.y))
                p.closeSubpath()
                return p
            }
            gctx.fill(diamond(9.5), with: .color(color.opacity(0.24)))
            gctx.fill(diamond(5.2), with: .color(color))
            gctx.stroke(diamond(5.2), with: .color(palette.canvasBg), lineWidth: 1.0)
        }

        func drawRetestPinRing(in gctx: inout GraphicsContext, at pt: CGPoint, color: Color) {
            let glow = CGRect(x: pt.x - 7.5, y: pt.y - 7.5, width: 15, height: 15)
            let ring = CGRect(x: pt.x - 4.4, y: pt.y - 4.4, width: 8.8, height: 8.8)
            let core = CGRect(x: pt.x - 1.6, y: pt.y - 1.6, width: 3.2, height: 3.2)
            gctx.fill(Path(ellipseIn: glow), with: .color(color.opacity(0.20)))
            gctx.stroke(Path(ellipseIn: ring), with: .color(palette.canvasBg), lineWidth: 2.2)
            gctx.stroke(Path(ellipseIn: ring), with: .color(color), lineWidth: 1.45)
            gctx.fill(Path(ellipseIn: core), with: .color(color))
        }

        func drawDashedArrow(in gctx: inout GraphicsContext, from p0: CGPoint, to p1: CGPoint, color: Color) {
            let dx = p1.x - p0.x
            let dy = p1.y - p0.y
            let dist = hypot(dx, dy)
            guard dist > 16 else { return }

            var line = Path()
            line.move(to: p0)
            line.addLine(to: p1)
            gctx.stroke(
                line,
                with: .color(color.opacity(0.82)),
                style: StrokeStyle(lineWidth: 1.5, dash: [6, 4])
            )

            let angle = atan2(dy, dx)
            let headLen: CGFloat = 8.5
            let spread: CGFloat = 0.44
            var head = Path()
            head.move(to: p1)
            head.addLine(to: CGPoint(x: p1.x - headLen * cos(angle - spread), y: p1.y - headLen * sin(angle - spread)))
            head.addLine(to: CGPoint(x: p1.x - headLen * cos(angle + spread), y: p1.y - headLen * sin(angle + spread)))
            head.closeSubpath()
            gctx.fill(head, with: .color(color.opacity(0.92)))
        }

        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))

            for ann in snapshot.annotations {
                if structural && !structureStyle.showHistory && !ann.isLiveRange { continue }
                let xOrigin = mapper.x(atTime: ann.originTime)
                let rightBoundTime = [ann.targetTime, ann.retestExpiryTime, ann.msbEndTime, ann.zoneEndTime]
                    .compactMap { $0 }.max() ?? (ann.originTime + 48 * 3600)
                let xRightBound = mapper.x(atTime: rightBoundTime)
                let minX = min(xOrigin, xRightBound)
                let maxX = max(xOrigin, xRightBound)
                if maxX < plot.minX - 220 || minX > plot.maxX + 220 {
                    continue
                }

                let isDimmed = ann.retestExpiredOrInvalidated && ann.entryTime == nil
                let alphaScale: Double = isDimmed ? 0.78 : 1.0
                let textAlpha: Double = isDimmed ? 0.90 : 1.0
                let modelCol = playbookV3AccentColor(kind: ann.kind, isLong: ann.isLong, stage: ann.stage)

                // 1) Mid reference dotted line
                // The live structure already draws its midpoint and axis tag in the level layer.
                if ann.showMidLine && !isDimmed && (!structural || (!ann.isLiveRange && structureStyle.showMidpoint)) {
                    let xm0 = max(plot.minX, mapper.x(atTime: ann.midStartTime))
                    let xm1 = min(plot.maxX, mapper.x(atTime: ann.midEndTime))
                    let ym = mapper.y(forPrice: ann.midPrice)
                    if xm1 > xm0 && ym >= plot.minY && ym <= plot.maxY {
                        var mp = Path()
                        mp.move(to: CGPoint(x: xm0, y: ym))
                        mp.addLine(to: CGPoint(x: xm1, y: ym))
                        layer.stroke(
                            mp,
                            with: .color(palette.midpointLine.opacity(0.50)),
                            style: StrokeStyle(lineWidth: 0.9, dash: [2, 3])
                        )
                    }
                }

                // 1.5) Pre-Sweep FVG (Price Inefficiency Magnet, toggled via `settings.showPreSweepFVG`)
                if settings.showPreSweepFVG,
                   let ft0 = ann.fvgStartTime, let ft1 = ann.fvgEndTime,
                   let flo = ann.fvgLow, let fhi = ann.fvgHigh, fhi > flo {
                    let fx0 = mapper.x(atTime: ft0)
                    let fx1 = max(fx0 + 22, mapper.x(atTime: ft1))
                    let fyTop = mapper.y(forPrice: fhi)
                    let fyBot = mapper.y(forPrice: flo)
                    let rawH = abs(fyBot - fyTop)
                    if rawH >= 6.0 {
                    let fRect = CGRect(x: fx0, y: min(fyTop, fyBot), width: fx1 - fx0, height: rawH)
                    if fRect.maxX >= plot.minX && fRect.minX <= plot.maxX {
                        // Distinct violet-amber tint so FVG never clashes with red Supply / green Demand
                        let fvgFill = ann.fvgIsBullish
                            ? Color(hex: 0xA78BFA, opacity: (palette.darkCanvas ? 0.14 : 0.16) * alphaScale)
                            : Color(hex: 0xF59E0B, opacity: (palette.darkCanvas ? 0.14 : 0.16) * alphaScale)
                        let fvgEdge = ann.fvgIsBullish
                            ? Color(hex: 0xA78BFA, opacity: 0.62 * alphaScale)
                            : Color(hex: 0xF59E0B, opacity: 0.65 * alphaScale)
                        let fvgInk = ann.fvgIsBullish
                            ? (palette.darkCanvas ? Color(hex: 0xDDD6FE) : Color(hex: 0x6D28D9))
                            : (palette.darkCanvas ? Color(hex: 0xFDE68A) : Color(hex: 0xB45309))

                        layer.fill(Path(fRect), with: .color(fvgFill))
                        layer.stroke(Path(fRect), with: .color(fvgEdge), style: StrokeStyle(lineWidth: 0.9, dash: [4, 3]))

                        // Subtle 50% CE midpoint dotted line inside the FVG box
                        var cePath = Path()
                        cePath.move(to: CGPoint(x: fRect.minX, y: fRect.midY))
                        cePath.addLine(to: CGPoint(x: fRect.maxX, y: fRect.midY))
                        layer.stroke(cePath, with: .color(fvgEdge.opacity(0.45)), style: StrokeStyle(lineWidth: 0.7, dash: [2, 3]))

                        if showTextLabels && fRect.width >= 30 && fRect.height >= 12 {
                            let fTag = ann.fvgIsBullish ? "FVG ↑" : "FVG ↓"
                            let fTxt = layer.resolve(
                                Text(fTag).font(chartPrimaryAnnotationFont(weight: .semibold, design: .monospaced)).foregroundStyle(fvgInk.opacity(0.92 * textAlpha))
                            )
                            let fSz = fTxt.measure(in: CGSize(width: 80, height: 14))
                            let tx = min(fRect.maxX - fSz.width * 0.5 - 4, plot.maxX - fSz.width * 0.5 - 4)
                            if tx >= fRect.minX + fSz.width * 0.5 + 2 {
                                layer.draw(fTxt, at: CGPoint(x: tx, y: fRect.midY), anchor: .center)
                            }
                        }
                    }
                    }
                }

                // 2) Strictly outer Supply / Demand zone + 30% deep retest trigger line
                if let zt0 = ann.zoneStartTime, let zt1 = ann.zoneEndTime,
                   let zlo = ann.zoneLow, let zhi = ann.zoneHigh {
                    let zx0 = mapper.x(atTime: zt0)
                    let zx1 = max(zx0 + 24, mapper.x(atTime: zt1))
                    let zyTop = mapper.y(forPrice: zhi)
                    let zyBot = mapper.y(forPrice: zlo)
                    let zRect = CGRect(x: zx0, y: min(zyTop, zyBot), width: zx1 - zx0, height: max(12, abs(zyBot - zyTop)))

                    let baseFill: Color = {
                        switch ann.kind {
                        case .m2a: return Color(hex: 0x38BDF8, opacity: 0.14 * alphaScale)
                        case .m2d: return Color(hex: 0xF05265, opacity: 0.16 * alphaScale)
                        case .m4a, .m4b: return Color(hex: 0xF5B74F, opacity: 0.15 * alphaScale)
                        default:
                            return ann.isDemandZone
                                ? Color(hex: 0x218B76, opacity: 0.16 * alphaScale)
                                : Color(hex: 0xA84152, opacity: 0.17 * alphaScale)
                        }
                    }()
                    let baseEdge: Color = {
                        switch ann.kind {
                        case .m2a: return Color(hex: 0x38BDF8, opacity: 0.48 * alphaScale)
                        case .m2d: return Color(hex: 0xF05265, opacity: 0.52 * alphaScale)
                        case .m4a, .m4b: return Color(hex: 0xF5B74F, opacity: 0.50 * alphaScale)
                        default:
                            return ann.isDemandZone
                                ? Color(hex: 0x37B59A, opacity: 0.48 * alphaScale)
                                : Color(hex: 0xD45C6F, opacity: 0.48 * alphaScale)
                        }
                    }()
                    layer.fill(Path(zRect), with: .color(baseFill))
                    if isDimmed || ann.stage == .watching {
                        layer.stroke(Path(zRect), with: .color(baseEdge), style: StrokeStyle(lineWidth: 0.80, dash: [4, 3]))
                    } else {
                        layer.stroke(Path(zRect), with: .color(baseEdge), lineWidth: 0.85)
                    }

                    // 30% Deep Retest Trigger Dashed Line inside outer SD box
                    if settings.showDeepRetestLine, let deepP = ann.deepRetestPrice {
                        let dy = mapper.y(forPrice: deepP)
                        if dy >= plot.minY && dy <= plot.maxY {
                            var dp = Path()
                            dp.move(to: CGPoint(x: zx0, y: dy))
                            dp.addLine(to: CGPoint(x: zx1, y: dy))
                            let dCol = (ann.isDemandZone ? Color(hex: 0x5EEAD4) : amberColor).opacity(0.88 * alphaScale)
                            layer.stroke(dp, with: .color(dCol), style: StrokeStyle(lineWidth: 1.15, dash: [4, 3]))
                            if showTextLabels && zRect.width >= 44 {
                                let pctInt = Int((settings.deepRetestRatio * 100).rounded())
                                let dTxt = layer.resolve(
                                    Text("\(pctInt)%").font(chartPrimaryAnnotationFont(weight: .semibold, design: .monospaced)).foregroundStyle(dCol)
                                )
                                let dSz = dTxt.measure(in: CGSize(width: 90, height: 14))
                                let tagX = min(zx1 - dSz.width * 0.5 - 4, plot.maxX - dSz.width * 0.5 - 4)
                                let tagY = ann.isDemandZone ? (dy + 7) : (dy - 7)
                                if tagX > zx0 + 12 {
                                    layer.draw(dTxt, at: CGPoint(x: tagX, y: tagY), anchor: .center)
                                }
                            }
                        }
                    }

                    if showTextLabels, let zLbl = ann.zoneLabel, zRect.width >= 44 {
                        let zInk: Color = {
                            switch ann.kind {
                            case .m2a: return Color(hex: 0xBAE6FD)
                            case .m2d: return Color(hex: 0xFDA4AF)
                            case .m4a, .m4b: return Color(hex: 0xFDE68A)
                            default:
                                return ann.isDemandZone ? Color(hex: 0xA7E8D8) : Color(hex: 0xF5A8B4)
                            }
                        }()
                        let rTxt = layer.resolve(Text(zLbl).font(chartPrimaryAnnotationFont(weight: .medium)).foregroundStyle(zInk.opacity(0.84 * textAlpha)))
                        layer.draw(rTxt, at: CGPoint(x: zRect.midX, y: zRect.midY), anchor: .center)
                    }
                }

                // 3) Causal 2/2 Swing MSB horizontal segment
                if let mt0 = ann.msbStartTime, let mt1 = ann.msbEndTime, let mp = ann.msbPrice {
                    let mx0 = mapper.x(atTime: mt0)
                    let mx1 = max(mx0 + 28, mapper.x(atTime: mt1))
                    let my = mapper.y(forPrice: mp)
                    var msbPath = Path()
                    msbPath.move(to: CGPoint(x: mx0, y: my))
                    msbPath.addLine(to: CGPoint(x: mx1, y: my))
                    let segCol = ((ann.kind == .m2d || ann.stage == .trap) ? shortCoral : msbCoral).opacity(textAlpha)
                    if ann.msbDashed {
                        layer.stroke(msbPath, with: .color(segCol.opacity(0.92)), style: StrokeStyle(lineWidth: 1.7, dash: [5, 4]))
                    } else {
                        layer.stroke(msbPath, with: .color(segCol), lineWidth: 1.85)
                    }
                    if showTextLabels, let mLbl = ann.msbLabel {
                        let mTxt = layer.resolve(Text(mLbl).font(chartPrimaryAnnotationFont(weight: .semibold, design: .monospaced)).foregroundStyle(segCol))
                        let mSz = mTxt.measure(in: CGSize(width: 200, height: 18))
                        let lx = (mx0 - mSz.width - 6 >= plot.minX + 4) ? (mx0 - mSz.width * 0.5 - 6) : (mx1 + mSz.width * 0.5 + 6)
                        let bgR = CGRect(x: lx - mSz.width * 0.5 - 3, y: my - mSz.height * 0.5 - 2, width: mSz.width + 6, height: mSz.height + 4)
                        layer.fill(Path(roundedRect: bgR, cornerRadius: 3), with: .color(pillBg.opacity(0.88)))
                        layer.draw(mTxt, at: CGPoint(x: lx, y: my), anchor: .center)
                        placedRects.append(bgR)
                    }
                }

                // 4) Direction dashed arrow (entry -> target)
                let origPt = CGPoint(x: xOrigin, y: mapper.y(forPrice: ann.originPrice))
                let entryPt: CGPoint? = {
                    guard let et = ann.entryTime, let ep = ann.entryPrice else { return nil }
                    return CGPoint(x: mapper.x(atTime: et), y: mapper.y(forPrice: ep))
                }()
                let retestPinPt: CGPoint? = {
                    guard let rt = ann.retestExtremeTime, let rp = ann.retestExtremePrice else { return nil }
                    return CGPoint(x: mapper.x(atTime: rt), y: mapper.y(forPrice: rp))
                }()
                let targetPt: CGPoint? = {
                    guard let tt = ann.targetTime, let tp = ann.targetPrice else { return nil }
                    return CGPoint(x: mapper.x(atTime: tt), y: mapper.y(forPrice: tp))
                }()

                if let tp = targetPt, !isDimmed {
                    drawDashedArrow(in: &layer, from: retestPinPt ?? entryPt ?? origPt, to: tp, color: modelCol)
                }

                // 5) V1.0-inspired ultra-clean pivots & minimal English pills (retest anchored strictly on wick extreme!)
                let origCol = ((ann.kind == .m1a || ann.kind == .m1c) ? amberColor : modelCol).opacity(textAlpha)
                drawHaloDot(in: &layer, at: origPt, color: origCol)
                drawPill(
                    in: &layer,
                    text: ann.originLabel,
                    anchor: origPt,
                    preferAbove: !ann.isLong,
                    color: origCol,
                    bold: false,
                    offsetX: 14
                )

                if let pinAnchor = retestPinPt ?? entryPt, let eLbl = ann.entryLabel {
                    // Clean V1.0 aesthetic: single crisp dot on the pullback wick extreme + concise pill
                    let eCol: Color = {
                        if ann.isLong {
                            return ann.isDeepRejectConfirmed ? longGreen : modelCol
                        }
                        return ann.isDeepRejectConfirmed ? shortCoral : amberColor
                    }()
                    drawHaloDot(in: &layer, at: pinAnchor, color: eCol)
                    drawPill(
                        in: &layer,
                        text: eLbl,
                        anchor: pinAnchor,
                        preferAbove: !ann.isLong,
                        color: eCol,
                        bold: true,
                        offsetX: 14
                    )
                }

                if let tp = targetPt, let tLbl = ann.targetLabel, !isDimmed {
                    drawHaloDot(in: &layer, at: tp, color: modelCol)
                    drawPill(
                        in: &layer,
                        text: tLbl,
                        anchor: tp,
                        preferAbove: ann.isLong,
                        color: modelCol,
                        bold: true,
                        offsetX: -120
                    )
                }
            }
        }
    }

    // MARK: - Top-Right Collapsible Live Playbook V3.0 Radar HUD

    @ViewBuilder
    func playbookV3LiveRadarHUD(
        radar: PlaybookV3LiveRadar,
        historyStats: PlaybookV3HistoryStats?,
        settings: PlaybookV3Settings
    ) -> some View {
        let accentCol: Color = {
            if radar.stage == .trap || radar.kind == .m2d { return Color(hex: 0xF05265) }
            if radar.stage == .invalidated { return palette.canvasTextMuted }
            if radar.stage == .watching { return Color(hex: 0xEAB354) }
            if radar.kind == .m2a { return Color(hex: 0x38BDF8) }
            if radar.kind == .m4a || radar.kind == .m4b { return Color(hex: 0xF5B74F) }
            if let isL = radar.isLong {
                return isL ? Color(hex: 0x34C796) : Color(hex: 0xE05A6D)
            }
            return palette.canvasTextSecondary
        }()
        let hudBg = palette.darkCanvas ? Color(hex: 0x0A141E, opacity: 0.91) : palette.canvasBg.opacity(0.95)
        let hudBorder: Color = (radar.stage == .trap || radar.kind == .m2d)
            ? Color(hex: 0xF05265, opacity: 0.55)
            : (palette.darkCanvas ? Color(hex: 0x1D3042) : palette.canvasHairline)
        let collapsed = config.wrappedValue.playbookHudCollapsed

        let countdownText: String? = {
            guard settings.showRetestCountdown, let rem = radar.retestRemainingSec, rem > 0 else { return nil }
            let totalMin = Int(rem / 60.0)
            let h = totalMin / 60
            let m = totalMin % 60
            return String(format: "余 %02dh%02dm", h, m)
        }()

        let stageShortCn: String = {
            switch radar.stage {
            case .active: return "运行中"
            case .msbConfirmed: return "待反抽回踩"
            case .watching: return "监控中"
            case .trap: return "假破陷阱"
            case .invalidated: return "已失效"
            case .mondayBuilding: return "建区间中"
            case .flat: return "区间震荡"
            }
        }()

        let scopeCn = radar.rangeScope == .monthlyFirstWeek ? "月首周" : radar.rangeScope.title
        let version = config.wrappedValue.showPlaybookModelsV6 ? "V6.0 研究" : (radar.rangeScope == .structure ? "V4.2" : "V3.0")

        if collapsed {
            Button {
                withAnimation(.easeOut(duration: 0.14)) {
                    config.wrappedValue.playbookHudCollapsed = false
                }
            } label: {
                HStack(spacing: 6) {
                    Text(version)
                        .font(chartAnnotationFont(9.5, weight: .bold, design: .monospaced))
                        .foregroundStyle(Color(hex: 0x38BDF8))
                        .padding(.horizontal, 4)
                        .padding(.vertical, 1)
                        .background(Color(hex: 0x38BDF8, opacity: 0.16))
                        .clipShape(RoundedRectangle(cornerRadius: 3))
                    Circle().fill(accentCol).frame(width: 6.5, height: 6.5)
                    Text(radar.badgeText)
                        .font(chartPrimaryAnnotationFont(weight: .semibold))
                        .foregroundStyle(accentCol)
                    if let qs = radar.qualityScore {
                        let gCol = playbookV3GradeColor(qs.grade)
                        Text(qs.shortBadge)
                            .font(chartAnnotationFont(9.5, weight: .bold, design: .monospaced))
                            .foregroundStyle(gCol)
                            .padding(.horizontal, 4.5)
                            .padding(.vertical, 1)
                            .background(gCol.opacity(0.16))
                            .overlay(RoundedRectangle(cornerRadius: 3).stroke(gCol.opacity(0.45), lineWidth: 0.7))
                            .clipShape(RoundedRectangle(cornerRadius: 3))
                    }
                    Text("· \(stageShortCn)")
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
            .help("展开 \(version) 实时剧本雷达")
        } else {
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 5) {
                    Text(version)
                        .font(chartAnnotationFont(9.5, weight: .bold, design: .monospaced))
                        .foregroundStyle(Color(hex: 0x38BDF8))
                        .padding(.horizontal, 4.5)
                        .padding(.vertical, 2)
                        .background(Color(hex: 0x38BDF8, opacity: 0.15))
                        .overlay(RoundedRectangle(cornerRadius: 3.5).stroke(Color(hex: 0x38BDF8, opacity: 0.45), lineWidth: 0.7))
                        .clipShape(RoundedRectangle(cornerRadius: 3.5))

                    Text(radar.badgeText)
                        .font(chartAnnotationFont(10.5, weight: .semibold))
                        .foregroundStyle(accentCol)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(accentCol.opacity(0.14))
                        .overlay(RoundedRectangle(cornerRadius: 4).stroke(accentCol.opacity(0.55), lineWidth: 0.8))
                        .clipShape(RoundedRectangle(cornerRadius: 4))

                    Text("\(scopeCn)·\(radar.timeframeLabel)")
                        .font(chartAnnotationFont(10, weight: .medium))
                        .foregroundStyle(palette.canvasTextMuted)
                        .lineLimit(1)

                    Spacer(minLength: 4)

                    if let qs = radar.qualityScore {
                        let gCol = playbookV3GradeColor(qs.grade)
                        Text(qs.fullBadge)
                            .font(chartAnnotationFont(9.5, weight: .bold, design: .monospaced))
                            .foregroundStyle(gCol)
                            .padding(.horizontal, 5)
                            .padding(.vertical, 1.5)
                            .background(gCol.opacity(0.16))
                            .overlay(RoundedRectangle(cornerRadius: 3.5).stroke(gCol.opacity(0.55), lineWidth: 0.75))
                            .clipShape(RoundedRectangle(cornerRadius: 3.5))
                    }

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
                    .help("收起 \(version) 剧本雷达")
                }

                Text(radar.headline)
                    .font(chartPrimaryAnnotationFont(weight: .semibold))
                    .foregroundStyle(palette.canvasTextPrimary)
                    .lineLimit(1)

                if (settings.showFactorBadges && !radar.factorTags.isEmpty) || countdownText != nil {
                    HStack(spacing: 4) {
                        if settings.showFactorBadges {
                            ForEach(radar.factorTags, id: \.self) { tag in
                                let tagCol: Color = {
                                    switch tag {
                                    case "Top20": return Color(hex: 0x34D399)
                                    case "PreFVG": return Color(hex: 0xF5B74F)
                                    case "TL4H": return Color(hex: 0x38BDF8)
                                    default: return Color(hex: 0xA78BFA)
                                    }
                                }()
                                Text(tag)
                                    .font(chartAnnotationFont(9.5, weight: .semibold, design: .monospaced))
                                    .foregroundStyle(tagCol)
                                    .padding(.horizontal, 5)
                                    .padding(.vertical, 1.5)
                                    .background(tagCol.opacity(0.14))
                                    .overlay(RoundedRectangle(cornerRadius: 3).stroke(tagCol.opacity(0.45), lineWidth: 0.7))
                                    .clipShape(RoundedRectangle(cornerRadius: 3))
                            }
                        }
                        if let cd = countdownText {
                            Spacer(minLength: 2)
                            HStack(spacing: 3) {
                                Image(systemName: "timer")
                                    .font(chartAnnotationFont(9))
                                Text(cd)
                                    .font(chartAnnotationFont(9.5, weight: .semibold, design: .monospaced))
                            }
                            .foregroundStyle(Color(hex: 0xEAB354))
                            .padding(.horizontal, 5)
                            .padding(.vertical, 1.5)
                            .background(Color(hex: 0xEAB354, opacity: 0.14))
                            .clipShape(RoundedRectangle(cornerRadius: 3))
                        }
                    }
                }

                if let qs = radar.qualityScore, !qs.reasons.isEmpty {
                    let gCol = playbookV3GradeColor(qs.grade)
                    let cnReasons = qs.reasons.map(localizePlaybookV3Reason).joined(separator: " · ")
                    Text("基础 45 · \(cnReasons)")
                        .font(chartAnnotationFont(9.5, weight: .medium))
                        .foregroundStyle(gCol.opacity(0.92))
                        .lineLimit(1)
                }

                VStack(alignment: .leading, spacing: 3) {
                    Text(radar.triggerDetail)
                        .font(chartPrimaryAnnotationFont(weight: .regular, design: .monospaced))
                        .foregroundStyle(palette.canvasTextSecondary)
                        .lineLimit(1)
                    Text(radar.riskTargetDetail)
                        .font(chartPrimaryAnnotationFont(weight: .regular, design: .monospaced))
                        .foregroundStyle(palette.canvasTextMuted)
                        .lineLimit(1)
                }

                if let warn = radar.warningNote {
                    HStack(spacing: 5) {
                        Image(systemName: "exclamationmark.triangle.fill")
                            .font(chartAnnotationFont(9.5))
                            .foregroundStyle(Color(hex: 0xE08963))
                        Text(warn)
                            .font(chartAnnotationFont(10, weight: .medium))
                            .foregroundStyle(Color(hex: 0xF5B89A))
                            .lineLimit(1)
                    }
                    .padding(.horizontal, 6)
                    .padding(.vertical, 3.5)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(Color(hex: 0xE05A6D, opacity: 0.13))
                    .overlay(RoundedRectangle(cornerRadius: 4).stroke(Color(hex: 0xE05A6D, opacity: 0.35), lineWidth: 0.7))
                    .clipShape(RoundedRectangle(cornerRadius: 4))
                }

                if let plan = radar.tradePlan, radar.stage != .invalidated {
                    let planCol: Color = plan.isLong ? Color(hex: 0x34C796) : Color(hex: 0xE05A6D)
                    let planId = playbookPlanID(plan, rangeKey: radar.rangeKey)
                    let alreadyPlaced = drawings.contains { $0.id == planId }
                    HStack(spacing: 6) {
                        Button {
                            commitPlaybookTradePlan(plan, rangeKey: radar.rangeKey)
                        } label: {
                            HStack(spacing: 4) {
                                Image(systemName: plan.isLong ? "arrow.up.right.square" : "arrow.down.right.square")
                                    .font(chartAnnotationFont(10, weight: .semibold))
                                Text(alreadyPlaced ? "更新计划框" : "生成计划框")
                                    .font(chartAnnotationFont(10, weight: .semibold))
                            }
                            .foregroundStyle(planCol)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 3.5)
                            .background(planCol.opacity(0.14))
                            .overlay(RoundedRectangle(cornerRadius: 4).stroke(planCol.opacity(0.45), lineWidth: 0.8))
                            .clipShape(RoundedRectangle(cornerRadius: 4))
                        }
                        .buttonStyle(.plain)
                        .help("仅在图表放入可拖动盈亏比仓位画图框，不涉及真实下单")

                        Spacer(minLength: 4)

                        Text("盈亏比 \(plan.rrText)")
                            .font(chartAnnotationFont(10, weight: .semibold, design: .monospaced))
                            .foregroundStyle(palette.canvasTextSecondary)
                    }
                }

                if let stats = historyStats, stats.sampleCount >= 2 {
                    HStack(spacing: 4) {
                        Image(systemName: "chart.bar.xaxis")
                            .font(chartAnnotationFont(9))
                            .foregroundStyle(palette.canvasTextMuted)
                        Text(stats.summaryText)
                            .font(chartAnnotationFont(9.5, weight: .medium, design: .monospaced))
                            .foregroundStyle(palette.canvasTextMuted)
                            .lineLimit(1)
                    }
                    .padding(.top, 1)
                }
            }
            .padding(10)
            .frame(width: 326, alignment: .leading)
            .background(hudBg)
            .overlay(RoundedRectangle(cornerRadius: 7).stroke(hudBorder, lineWidth: 1))
            .clipShape(RoundedRectangle(cornerRadius: 7))
            .shadow(color: Color.black.opacity(0.28), radius: 12, y: 4)
        }
    }

    private func playbookPlanID(_ plan: PlaybookV3TradePlan, rangeKey: String) -> String {
        let prefix = playbookSnapshot.rangeScope == .structure ? "pv4-\(activePeriod.rawValue)" : "pv3"
        return "\(prefix)-plan-\(rangeKey)-\(plan.kind.rawValue)"
    }

    private func commitPlaybookTradePlan(_ plan: PlaybookV3TradePlan, rangeKey: String) {
        let planId = playbookPlanID(plan, rangeKey: rangeKey)
        let rightTime = plan.entryTime + max(activePeriod.seconds * 24.0, 6.0 * 3600.0)
        let item = ChartDrawingItem(
            id: planId,
            type: plan.isLong ? .long : .short,
            points: [
                DrawingPoint(time: plan.entryTime, price: plan.entryPrice),
                DrawingPoint(time: rightTime, price: plan.tpPrice),
                DrawingPoint(time: rightTime, price: plan.slPrice),
            ],
            colorHex: plan.isLong ? 0x089981 : 0xF23645,
            lineWidth: 1.4,
            lineStyle: .solid,
            extendRight: false,
            text: plan.note
        )
        if drawings.contains(where: { $0.id == planId }) {
            onUpdateDrawing(item, true)
        } else {
            onCommitDrawing(item)
        }
        onSelectDrawing(item.id)
    }

    private func localizePlaybookV3Reason(_ r: String) -> String {
        r.replacingOccurrences(of: "Deep +", with: "深踩拒收 +")
         .replacingOccurrences(of: "Retest +", with: "边沿拒收 +")
         .replacingOccurrences(of: "Top20 +", with: "主流前20 +")
         .replacingOccurrences(of: "PreFVG +", with: "扫前FVG +")
         .replacingOccurrences(of: "TL4H +", with: "4H趋势线 +")
         .replacingOccurrences(of: "Fast<=6h +", with: "6h快回踩 +")
         .replacingOccurrences(of: "Resonance +", with: "同周共振 +")
         .replacingOccurrences(of: "Lone ", with: "孤狼 ")
         .replacingOccurrences(of: "Slow>6h ", with: "慢回踩 ")
    }
}

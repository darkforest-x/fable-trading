import SwiftUI

extension DesktopCandleCanvas {
    // MARK: - Playbook M1–M4 Native Canvas Overlay (1:1 /playbook/ Ocean-Slate Style)

    private func playbookModelAccentColor(kind: PlaybookModelKind, isLong: Bool, stage: PlaybookLiveStage? = nil) -> Color {
        if stage == .trap {
            return Color(hex: 0xF05265)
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

    func drawPlaybookModels(
        ctx: inout GraphicsContext,
        snapshot: PlaybookModelSnapshot,
        mapper: ChartCoordinateMapper
    ) {
        guard !snapshot.annotations.isEmpty else { return }
        let plot = mapper.plot
        let showTextLabels = controller.spacing >= 2.2

        let amberColor = Color(hex: 0xEAB354)
        let msbCoral = Color(hex: 0xE08963)
        let pillBg = palette.darkCanvas ? Color(hex: 0x0A141E, opacity: 0.92) : palette.canvasBg.opacity(0.94)

        // Track placed label rects in screen coords to avoid overlaps within plot
        var placedRects: [CGRect] = []

        func drawPill(
            in gctx: inout GraphicsContext,
            text: String,
            anchor: CGPoint,
            preferAbove: Bool,
            color: Color,
            bold: Bool = false,
            offsetX: CGFloat = 22
        ) {
            guard showTextLabels else { return }
            let font = Font.system(size: 10.5, weight: bold ? .semibold : .medium, design: .monospaced)
            let resolved = gctx.resolve(Text(text).font(font).foregroundStyle(color))
            let sz = resolved.measure(in: CGSize(width: 240, height: 24))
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

            // Clamp softly inside plot
            let cx = min(max(bestRect.minX, plot.minX + 4), max(plot.minX + 4, plot.maxX - pw - 4))
            let cy = min(max(bestRect.minY, plot.minY + 34), max(plot.minY + 34, plot.maxY - ph - 6))
            let finalRect = CGRect(x: cx, y: cy, width: pw, height: ph)
            placedRects.append(finalRect)

            // Connector line from anchor dot to nearest pill edge
            let targetPt = CGPoint(
                x: min(max(anchor.x, finalRect.minX), finalRect.maxX),
                y: min(max(anchor.y, finalRect.minY), finalRect.maxY)
            )
            var conn = Path()
            conn.move(to: anchor)
            conn.addLine(to: targetPt)
            gctx.stroke(conn, with: .color(color.opacity(0.70)), lineWidth: 1.0)

            let rr = Path(roundedRect: finalRect, cornerRadius: 4)
            gctx.fill(rr, with: .color(pillBg))
            gctx.stroke(rr, with: .color(color.opacity(0.82)), lineWidth: 0.9)
            gctx.draw(resolved, at: CGPoint(x: finalRect.midX, y: finalRect.midY), anchor: .center)
        }

        func drawHaloDot(in gctx: inout GraphicsContext, at pt: CGPoint, color: Color) {
            let outer = CGRect(x: pt.x - 7, y: pt.y - 7, width: 14, height: 14)
            let inner = CGRect(x: pt.x - 3.2, y: pt.y - 3.2, width: 6.4, height: 6.4)
            gctx.fill(Path(ellipseIn: outer), with: .color(color.opacity(0.24)))
            gctx.fill(Path(ellipseIn: inner), with: .color(color))
            gctx.stroke(Path(ellipseIn: inner), with: .color(palette.canvasBg), lineWidth: 0.8)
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
                with: .color(color.opacity(0.80)),
                style: StrokeStyle(lineWidth: 1.5, dash: [6, 4])
            )

            // Crisp arrowhead
            let angle = atan2(dy, dx)
            let headLen: CGFloat = 8.5
            let spread: CGFloat = 0.44
            var head = Path()
            head.move(to: p1)
            head.addLine(to: CGPoint(
                x: p1.x - headLen * cos(angle - spread),
                y: p1.y - headLen * sin(angle - spread)
            ))
            head.addLine(to: CGPoint(
                x: p1.x - headLen * cos(angle + spread),
                y: p1.y - headLen * sin(angle + spread)
            ))
            head.closeSubpath()
            gctx.fill(head, with: .color(color.opacity(0.90)))
        }

        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))

            for ann in snapshot.annotations {
                let xOrigin = mapper.x(atTime: ann.originTime)
                let xRightBound = mapper.x(atTime: ann.targetTime ?? ann.msbEndTime ?? ann.zoneEndTime ?? (ann.originTime + 72 * 3600))
                let minX = min(xOrigin, xRightBound)
                let maxX = max(xOrigin, xRightBound)
                // Viewport culling for 60fps silky pan/zoom
                if maxX < plot.minX - 200 || minX > plot.maxX + 200 {
                    continue
                }

                // 1) Mid dotted line when Mid is the relevant TP
                if ann.showMidLine {
                    let xm0 = max(plot.minX, mapper.x(atTime: ann.midStartTime))
                    let xm1 = min(plot.maxX, mapper.x(atTime: ann.midEndTime))
                    let ym = mapper.y(forPrice: ann.midPrice)
                    if xm1 > xm0 && ym >= plot.minY && ym <= plot.maxY {
                        var mp = Path()
                        mp.move(to: CGPoint(x: xm0, y: ym))
                        mp.addLine(to: CGPoint(x: xm1, y: ym))
                        layer.stroke(
                            mp,
                            with: .color(palette.midpointLine.opacity(0.55)),
                            style: StrokeStyle(lineWidth: 0.9, dash: [2, 3])
                        )
                    }
                }

                // 2) Translucent Demand / Supply zone
                let modelCol = playbookModelAccentColor(kind: ann.kind, isLong: ann.isLong, stage: ann.stage)
                if let zt0 = ann.zoneStartTime, let zt1 = ann.zoneEndTime,
                   let zlo = ann.zoneLow, let zhi = ann.zoneHigh {
                    let zx0 = mapper.x(atTime: zt0)
                    let zx1 = max(zx0 + 22, mapper.x(atTime: zt1))
                    let zyTop = mapper.y(forPrice: zhi)
                    let zyBot = mapper.y(forPrice: zlo)
                    let zRect = CGRect(x: zx0, y: min(zyTop, zyBot), width: zx1 - zx0, height: max(12, abs(zyBot - zyTop)))
                    let zFill: Color = {
                        switch ann.kind {
                        case .m2a: return Color(hex: 0x38BDF8, opacity: 0.17)
                        case .m2d: return Color(hex: 0xF05265, opacity: 0.22)
                        case .m4a, .m4b: return Color(hex: 0xF5B74F, opacity: 0.19)
                        default:
                            return ann.isDemandZone ? Color(hex: 0x218B76, opacity: 0.21) : Color(hex: 0xA84152, opacity: 0.22)
                        }
                    }()
                    let zEdge: Color = {
                        switch ann.kind {
                        case .m2a: return Color(hex: 0x38BDF8, opacity: 0.62)
                        case .m2d: return Color(hex: 0xF05265, opacity: 0.66)
                        case .m4a, .m4b: return Color(hex: 0xF5B74F, opacity: 0.64)
                        default:
                            return ann.isDemandZone ? Color(hex: 0x37B59A, opacity: 0.58) : Color(hex: 0xD45C6F, opacity: 0.58)
                        }
                    }()
                    layer.fill(Path(zRect), with: .color(zFill))
                    layer.stroke(Path(zRect), with: .color(zEdge), lineWidth: 0.85)
                    if showTextLabels, let zLbl = ann.zoneLabel, zRect.width >= 38 {
                        let zInk: Color = {
                            switch ann.kind {
                            case .m2a: return Color(hex: 0xBAE6FD)
                            case .m2d: return Color(hex: 0xFDA4AF)
                            case .m4a, .m4b: return Color(hex: 0xFDE68A)
                            default:
                                return ann.isDemandZone ? Color(hex: 0xA7E8D8) : Color(hex: 0xF5A8B4)
                            }
                        }()
                        let rTxt = layer.resolve(Text(zLbl).font(.system(size: 10, weight: .medium)).foregroundStyle(zInk.opacity(0.92)))
                        layer.draw(rTxt, at: CGPoint(x: zRect.midX, y: zRect.midY), anchor: .center)
                    }
                }

                // 3) Coral MSB horizontal short segment
                if let mt0 = ann.msbStartTime, let mt1 = ann.msbEndTime, let mp = ann.msbPrice {
                    let mx0 = mapper.x(atTime: mt0)
                    let mx1 = max(mx0 + 28, mapper.x(atTime: mt1))
                    let my = mapper.y(forPrice: mp)
                    var msbPath = Path()
                    msbPath.move(to: CGPoint(x: mx0, y: my))
                    msbPath.addLine(to: CGPoint(x: mx1, y: my))
                    let segCol = (ann.kind == .m2d || ann.stage == .trap) ? Color(hex: 0xF05265) : msbCoral
                    if ann.msbDashed {
                        layer.stroke(msbPath, with: .color(segCol.opacity(0.92)), style: StrokeStyle(lineWidth: 1.7, dash: [5, 4]))
                    } else {
                        layer.stroke(msbPath, with: .color(segCol), lineWidth: 1.8)
                    }
                    if showTextLabels, let mLbl = ann.msbLabel {
                        let mTxt = layer.resolve(Text(mLbl).font(.system(size: 10, weight: .semibold, design: .monospaced)).foregroundStyle(segCol))
                        let mSz = mTxt.measure(in: CGSize(width: 180, height: 18))
                        let lx = (mx0 - mSz.width - 6 >= plot.minX + 4) ? (mx0 - mSz.width * 0.5 - 6) : (mx1 + mSz.width * 0.5 + 6)
                        let bgR = CGRect(x: lx - mSz.width * 0.5 - 3, y: my - mSz.height * 0.5 - 2, width: mSz.width + 6, height: mSz.height + 4)
                        layer.fill(Path(roundedRect: bgR, cornerRadius: 3), with: .color(pillBg.opacity(0.85)))
                        layer.draw(mTxt, at: CGPoint(x: lx, y: my), anchor: .center)
                        placedRects.append(bgR)
                    }
                }

                // 4) Dashed direction arrow (entry/origin -> target)
                let origPt = CGPoint(x: xOrigin, y: mapper.y(forPrice: ann.originPrice))
                let entryPt: CGPoint? = {
                    guard let et = ann.entryTime, let ep = ann.entryPrice else { return nil }
                    return CGPoint(x: mapper.x(atTime: et), y: mapper.y(forPrice: ep))
                }()
                let targetPt: CGPoint? = {
                    guard let tt = ann.targetTime, let tp = ann.targetPrice else { return nil }
                    return CGPoint(x: mapper.x(atTime: tt), y: mapper.y(forPrice: tp))
                }()

                if let tp = targetPt {
                    let fromPt = entryPt ?? origPt
                    drawDashedArrow(in: &layer, from: fromPt, to: tp, color: modelCol)
                }

                // 5) Glowing pivots + crisp callout pills
                let origCol: Color = (ann.kind == .m1c) ? amberColor : modelCol
                drawHaloDot(in: &layer, at: origPt, color: origCol)
                drawPill(
                    in: &layer,
                    text: ann.originLabel,
                    anchor: origPt,
                    preferAbove: !ann.isLong,
                    color: origCol,
                    bold: false,
                    offsetX: 16
                )

                if let ep = entryPt, let eLbl = ann.entryLabel {
                    let eCol = ann.isLong ? modelCol : amberColor
                    drawHaloDot(in: &layer, at: ep, color: eCol)
                    drawPill(
                        in: &layer,
                        text: eLbl,
                        anchor: ep,
                        preferAbove: !ann.isLong,
                        color: eCol,
                        bold: false,
                        offsetX: 20
                    )
                }

                if let tp = targetPt, let tLbl = ann.targetLabel {
                    let tCol = modelCol
                    drawHaloDot(in: &layer, at: tp, color: tCol)
                    drawPill(
                        in: &layer,
                        text: tLbl,
                        anchor: tp,
                        preferAbove: ann.isLong,
                        color: tCol,
                        bold: true,
                        offsetX: -120
                    )
                }
            }
        }
    }

    // MARK: - Top-Right Collapsible Live Playbook Radar HUD

    @ViewBuilder
    func playbookLiveRadarHUD(radar: PlaybookLiveRadar, versionTag: String = "V2.0") -> some View {
        let accentCol: Color = {
            if radar.stage == .trap || radar.kind == .m2d { return Color(hex: 0xF05265) }
            if radar.stage == .watching { return Color(hex: 0xEAB354) }
            if radar.kind == .m2a { return Color(hex: 0x38BDF8) }
            if radar.kind == .m4a || radar.kind == .m4b { return Color(hex: 0xF5B74F) }
            if let isL = radar.isLong {
                return isL ? Color(hex: 0x34C796) : Color(hex: 0xE05A6D)
            }
            return palette.canvasTextSecondary
        }()
        let hudBg = palette.darkCanvas ? Color(hex: 0x0A141E, opacity: 0.90) : palette.canvasBg.opacity(0.94)
        let hudBorder: Color = (radar.stage == .trap || radar.kind == .m2d)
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
                    Text(versionTag)
                        .font(.system(size: 9.5, weight: .bold, design: .monospaced))
                        .foregroundStyle(palette.canvasTextSecondary)
                        .padding(.horizontal, 4)
                        .padding(.vertical, 1)
                        .background(palette.canvasHairline.opacity(0.4))
                        .clipShape(RoundedRectangle(cornerRadius: 3))
                    if radar.stage == .trap {
                        Image(systemName: "exclamationmark.shield.fill")
                            .font(.system(size: 10))
                            .foregroundStyle(accentCol)
                    } else {
                        Circle().fill(accentCol).frame(width: 6.5, height: 6.5)
                    }
                    Text(radar.badgeText)
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundStyle(accentCol)
                    Text("· \(radar.stage.rawValue)")
                        .font(.system(size: 10.5, weight: .medium))
                        .foregroundStyle(palette.canvasTextSecondary)
                    Image(systemName: "chevron.down")
                        .font(.system(size: 9, weight: .semibold))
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
            .help("展开实时剧本雷达")
        } else {
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 6) {
                    Text(versionTag)
                        .font(.system(size: 9.5, weight: .bold, design: .monospaced))
                        .foregroundStyle(palette.canvasTextSecondary)
                        .padding(.horizontal, 4.5)
                        .padding(.vertical, 2)
                        .background(palette.canvasHairline.opacity(0.38))
                        .clipShape(RoundedRectangle(cornerRadius: 3.5))
                    HStack(spacing: 4) {
                        if radar.stage == .trap {
                            Image(systemName: "exclamationmark.shield.fill")
                                .font(.system(size: 9.5))
                                .foregroundStyle(accentCol)
                        }
                        Text(radar.badgeText)
                            .font(.system(size: 10.5, weight: .semibold))
                            .foregroundStyle(accentCol)
                    }
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(accentCol.opacity(0.14))
                    .overlay(RoundedRectangle(cornerRadius: 4).stroke(accentCol.opacity(0.55), lineWidth: 0.8))
                    .clipShape(RoundedRectangle(cornerRadius: 4))

                    Text(radar.stage.rawValue)
                        .font(.system(size: 10.5, weight: .medium))
                        .foregroundStyle(radar.stage == .trap ? accentCol : palette.canvasTextSecondary)

                    Spacer(minLength: 4)

                    Button {
                        withAnimation(.easeOut(duration: 0.14)) {
                            config.wrappedValue.playbookHudCollapsed = true
                        }
                    } label: {
                        Image(systemName: "chevron.up")
                            .font(.system(size: 9.5, weight: .semibold))
                            .foregroundStyle(palette.canvasTextMuted)
                            .frame(width: 18, height: 18)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .help("收起剧本雷达")
                }

                Text(radar.headline)
                    .font(.system(size: 11.5, weight: .semibold))
                    .foregroundStyle(palette.canvasTextPrimary)
                    .lineLimit(1)

                VStack(alignment: .leading, spacing: 3) {
                    Text(radar.triggerDetail)
                        .font(.system(size: 10.5, weight: .regular, design: .monospaced))
                        .foregroundStyle(palette.canvasTextSecondary)
                        .lineLimit(1)
                    Text(radar.riskTargetDetail)
                        .font(.system(size: 10.5, weight: .regular, design: .monospaced))
                        .foregroundStyle(palette.canvasTextMuted)
                        .lineLimit(1)
                }

                if let warn = radar.warningNote {
                    HStack(spacing: 5) {
                        Image(systemName: "exclamationmark.triangle.fill")
                            .font(.system(size: 9.5))
                            .foregroundStyle(Color(hex: 0xE08963))
                        Text(warn)
                            .font(.system(size: 10, weight: .medium))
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
            }
            .padding(10)
            .frame(width: 274, alignment: .leading)
            .background(hudBg)
            .overlay(RoundedRectangle(cornerRadius: 7).stroke(hudBorder, lineWidth: 1))
            .clipShape(RoundedRectangle(cornerRadius: 7))
            .shadow(color: Color.black.opacity(0.28), radius: 12, y: 4)
        }
    }
}

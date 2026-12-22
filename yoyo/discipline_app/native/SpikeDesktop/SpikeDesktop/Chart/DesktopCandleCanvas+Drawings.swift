import AppKit
import SwiftUI

extension DesktopCandleCanvas {
    // MARK: - User Drawings & Quick Measure

    func drawUserDrawings(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper) -> [RayPriceTag] {
        var all: [ChartDrawingItem] = config.wrappedValue.showDrawings ? drawings : []
        if let draft = controller.draftDrawing, !draft.points.isEmpty {
            if config.wrappedValue.showDrawings || draft.type == .zoomIn || draft.type == .measure {
                var previewPoints = draft.points
                if let hover = controller.hoverPoint, mapper.plot.contains(hover),
                   previewPoints.count < draft.type.requiredPoints {
                    let effectivePoint = computeDrawingPoint(cursor: hover, origin: previewPoints.last, modifiers: controller.hoverModifiers, mapper: mapper).point
                    previewPoints.append(effectivePoint)
                }
                all.append(ChartDrawingItem(id: "__draft__", type: draft.type, points: previewPoints))
            }
        } else if config.wrappedValue.showDrawings && (activeTool == .long || activeTool == .short),
                  let hover = controller.hoverPoint,
                  mapper.plot.contains(hover) {
            // Instant TradingView ghost preview box under cursor before one-click placement
            let snap = computeDrawingPoint(cursor: hover, origin: nil, modifiers: controller.hoverModifiers, mapper: mapper)
            let pts = makeDefaultPositionPoints(type: activeTool, entry: snap.point, mapper: mapper)
            all.append(ChartDrawingItem(id: "__draft__", type: activeTool, points: pts))
        }
        guard !all.isEmpty else { return [] }

        let plot = mapper.plot
        var rayTags: [RayPriceTag] = []
        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))
            for d in all {
                let isDraft = (d.id == "__draft__")
                let isSelected = (d.id == controller.selectedDrawingId)
                let isHovered = (d.id == controller.hoveredDrawingId && activeTool == .select)
                let pts = d.points.map { CGPoint(x: mapper.x(atTime: $0.time), y: mapper.y(forPrice: $0.price)) }
                guard let p0 = pts.first else { continue }

                let baseColor = d.colorHex.map { Color(hex: $0) } ?? palette.accent
                let baseWidth = CGFloat(d.lineWidth ?? ChartDrawingItem.defaultLineWidth(for: d.type))
                let drawWidth = isSelected ? (baseWidth + 0.35) : (isHovered ? baseWidth + 0.25 : baseWidth)
                let dash = (d.lineStyle ?? .solid).dashPattern
                let strokeStyle = dash.isEmpty
                    ? StrokeStyle(lineWidth: drawWidth, lineCap: .round, lineJoin: .round)
                    : StrokeStyle(lineWidth: drawWidth, lineCap: .round, lineJoin: .round, dash: dash)

                switch d.type {
                case .hline:
                    let y = snapHalf(p0.y)
                    var p = Path()
                    p.move(to: CGPoint(x: plot.minX, y: y))
                    p.addLine(to: CGPoint(x: plot.maxX, y: y))
                    layer.stroke(p, with: .color(baseColor), style: strokeStyle)

                case .vline:
                    let x = snapHalf(p0.x)
                    guard x >= plot.minX - 2 && x <= plot.maxX + 2 else { break }
                    var p = Path()
                    p.move(to: CGPoint(x: x, y: plot.minY))
                    p.addLine(to: CGPoint(x: x, y: plot.maxY))
                    layer.stroke(p, with: .color(baseColor), style: strokeStyle)
                    if isSelected || isHovered || isDraft {
                        let tLabel = PriceFormatter.shanghaiWeekdayBadge(epochSeconds: d.points[0].time, period: activePeriod)
                        let pillW = CGFloat(tLabel.count) * 6.5 + 14
                        let pill = CGRect(
                            x: min(max(x - pillW * 0.5, plot.minX + 4), plot.maxX - pillW - 4),
                            y: plot.maxY - 22,
                            width: pillW,
                            height: 17
                        )
                        layer.fill(Path(roundedRect: pill, cornerRadius: 3), with: .color(baseColor.opacity(0.92)))
                        layer.draw(
                            Text(tLabel).font(chartPrimaryAnnotationFont(weight: .semibold, design: .monospaced)).foregroundStyle(.white),
                            at: CGPoint(x: pill.midX, y: pill.midY)
                        )
                    }

                case .hray:
                    let y = snapHalf(p0.y)
                    let startX = max(plot.minX, p0.x)
                    if startX <= plot.maxX {
                        var p = Path()
                        p.move(to: CGPoint(x: startX, y: y))
                        p.addLine(to: CGPoint(x: plot.maxX, y: y))
                        layer.stroke(p, with: .color(baseColor), style: strokeStyle)
                        if !isDraft, p0.y >= plot.minY, p0.y <= plot.maxY {
                            // Keep the saved price exact even when the stroke snaps to a half pixel.
                            rayTags.append(RayPriceTag(price: d.points[0].price, y: y, color: baseColor))
                        }
                    }

                case .trend, .ray:
                    guard pts.count >= 2 else { break }
                    let extend = (d.type == .ray) || (d.extendRight == true)
                    let clipped: (CGPoint, CGPoint)? = extend
                        ? ChartLineClipper.clipRay(origin: p0, through: pts[1], to: plot)
                        : ChartLineClipper.clipSegment(p0, pts[1], to: plot)
                    if let (c1, c2) = clipped {
                        var p = Path()
                        p.move(to: c1)
                        p.addLine(to: c2)
                        layer.stroke(p, with: .color(baseColor), style: strokeStyle)
                        if !isDraft, d.type == .ray, c2.x > c1.x, abs(c2.x - plot.maxX) < 1e-6 {
                            rayTags.append(RayPriceTag(price: mapper.price(forY: c2.y), y: c2.y, color: baseColor))
                        }
                    }
                    // Show inline % / bars pill while drawing or editing trendline / ray
                    if isDraft || isSelected {
                        let pA = d.points[0], pB = d.points[1]
                        let pct = (pB.price / max(1e-9, pA.price) - 1) * 100
                        let barCnt = Int(round(abs(pB.time - pA.time) / activePeriod.seconds))
                        let info = String(format: "%+.2f%% · %d根", pct, barCnt)
                        let pillW = CGFloat(info.count) * 6.5 + 14
                        let pill = CGRect(
                            x: min(max(pts[1].x + 8, plot.minX + 6), plot.maxX - pillW - 6),
                            y: min(max(pts[1].y - 22, plot.minY + 6), plot.maxY - 24),
                            width: pillW,
                            height: 18
                        )
                        layer.fill(Path(roundedRect: pill, cornerRadius: 4), with: .color(baseColor.opacity(0.92)))
                        layer.draw(
                            Text(info).font(chartPrimaryAnnotationFont(weight: .semibold, design: .monospaced)).foregroundStyle(.white),
                            at: CGPoint(x: pill.midX, y: pill.midY)
                        )
                    }

                case .rect:
                    guard pts.count >= 2 else { break }
                    let rect = CGRect(
                        x: min(p0.x, pts[1].x),
                        y: min(p0.y, pts[1].y),
                        width: max(1, abs(pts[1].x - p0.x)),
                        height: max(1, abs(pts[1].y - p0.y))
                    )
                    layer.fill(Path(rect), with: .color(baseColor.opacity(isSelected ? 0.16 : 0.11)))
                    layer.stroke(Path(rect), with: .color(baseColor.opacity(isSelected || isHovered ? 0.96 : 0.78)), style: strokeStyle)
                    if isDraft || isSelected {
                        let pA = d.points[0], pB = d.points[1]
                        let pct = abs(pB.price / max(1e-9, pA.price) - 1) * 100
                        let barCnt = Int(round(abs(pB.time - pA.time) / activePeriod.seconds))
                        let info = String(format: "区域 %.2f%% · %d根", pct, barCnt)
                        let pillW = CGFloat(info.count) * 6.5 + 14
                        let pill = CGRect(
                            x: min(max(rect.midX - pillW * 0.5, plot.minX + 6), plot.maxX - pillW - 6),
                            y: max(plot.minY + 6, rect.minY - 22),
                            width: pillW,
                            height: 18
                        )
                        layer.fill(Path(roundedRect: pill, cornerRadius: 4), with: .color(baseColor.opacity(0.90)))
                        layer.draw(
                            Text(info).font(chartPrimaryAnnotationFont(weight: .semibold, design: .monospaced)).foregroundStyle(.white),
                            at: CGPoint(x: pill.midX, y: pill.midY)
                        )
                    }

                case .text:
                    let labelText = (d.text?.isEmpty == false ? d.text! : "文字标注")
                    let labelW = max(54, CGFloat(labelText.count) * 9.0 + 16)
                    let box = CGRect(x: p0.x - 6, y: p0.y - 12, width: labelW, height: 24)
                    layer.fill(Path(roundedRect: box, cornerRadius: 4), with: .color(palette.canvasBg.opacity(0.84)))
                    if isSelected || isHovered {
                        layer.stroke(Path(roundedRect: box, cornerRadius: 4), with: .color(baseColor.opacity(0.8)), lineWidth: 1.1)
                    }
                    layer.draw(
                        Text(labelText)
                            .font(chartPrimaryAnnotationFont(weight: .medium))
                            .foregroundStyle(baseColor),
                        at: CGPoint(x: p0.x, y: p0.y),
                        anchor: .leading
                    )

                case .zoomIn:
                    guard pts.count >= 2 else { break }
                    let rect = CGRect(
                        x: min(p0.x, pts[1].x),
                        y: min(p0.y, pts[1].y),
                        width: max(1, abs(pts[1].x - p0.x)),
                        height: max(1, abs(pts[1].y - p0.y))
                    )
                    let zoomCol = Color(hex: 0x2962FF)
                    layer.fill(Path(rect), with: .color(zoomCol.opacity(0.12)))
                    layer.stroke(Path(rect), with: .color(zoomCol.opacity(0.85)), style: StrokeStyle(lineWidth: 1.1, dash: [4, 3]))
                    if rect.width >= 56 && rect.height >= 24 {
                        layer.draw(
                            Text("放大选区")
                                .font(chartAnnotationFont(10, weight: .semibold))
                                .foregroundStyle(zoomCol),
                            at: CGPoint(x: rect.midX, y: rect.midY)
                        )
                    }

                case .channel:
                    guard pts.count >= 2 else { break }
                    if let (c1, c2) = ChartLineClipper.clipSegment(p0, pts[1], to: plot) {
                        var p = Path(); p.move(to: c1); p.addLine(to: c2)
                        layer.stroke(p, with: .color(baseColor), style: strokeStyle)
                    }
                    if pts.count >= 3 {
                        let dy = pts[2].y - p0.y
                        let q0 = CGPoint(x: p0.x, y: p0.y + dy)
                        let q1 = CGPoint(x: pts[1].x, y: pts[1].y + dy)
                        var fill = Path()
                        fill.move(to: p0); fill.addLine(to: pts[1]); fill.addLine(to: q1); fill.addLine(to: q0); fill.closeSubpath()
                        layer.fill(fill, with: .color(baseColor.opacity(0.08)))
                        if let (c1, c2) = ChartLineClipper.clipSegment(q0, q1, to: plot) {
                            var p = Path(); p.move(to: c1); p.addLine(to: c2)
                            layer.stroke(p, with: .color(baseColor), style: strokeStyle)
                        }
                        // Midline dashed
                        let m0 = CGPoint(x: p0.x, y: p0.y + dy * 0.5)
                        let m1 = CGPoint(x: pts[1].x, y: pts[1].y + dy * 0.5)
                        if let (c1, c2) = ChartLineClipper.clipSegment(m0, m1, to: plot) {
                            var mid = Path(); mid.move(to: c1); mid.addLine(to: c2)
                            layer.stroke(mid, with: .color(baseColor.opacity(0.55)), style: StrokeStyle(lineWidth: 1.0, dash: [4, 4]))
                        }
                    }

                case .fib:
                    guard pts.count >= 2 else { break }
                    let fs = d.fibSettings ?? defaultFibSettings
                    let rawLeft = min(p0.x, pts[1].x)
                    let rawRight = max(max(p0.x, pts[1].x), rawLeft + 48)
                    let lineStartX: CGFloat = (fs.extendMode == .left || fs.extendMode == .both) ? plot.minX : rawLeft
                    let aPrice = d.points[0].price, bPrice = d.points[1].price
                    let span = aPrice - bPrice

                    if fs.showOteZone && abs(span) > 1e-12 {
                        let otePriceA = bPrice + span * 0.705
                        let otePriceB = bPrice + span * 0.79
                        let oteYA = snapHalf(mapper.y(forPrice: otePriceA))
                        let oteYB = snapHalf(mapper.y(forPrice: otePriceB))
                        let topY = min(oteYA, oteYB)
                        let botY = max(oteYA, oteYB)
                        if botY >= plot.minY && topY <= plot.maxY {
                            let rawZoneEndX: CGFloat = (fs.extendMode == .right || fs.extendMode == .both) ? plot.maxX : rawRight
                            let x0 = max(plot.minX, lineStartX)
                            let x1 = min(plot.maxX, rawZoneEndX)
                            let h = max(1, botY - topY)
                            if x1 > x0 + 2 {
                                let oteRect = CGRect(x: x0, y: topY, width: x1 - x0, height: h)
                                let oteCol = Color(hex: fs.oteColorHex)
                                layer.fill(Path(oteRect), with: .color(oteCol.opacity(isSelected ? 0.24 : 0.18)))
                                layer.stroke(Path(oteRect), with: .color(oteCol.opacity(isSelected ? 0.68 : 0.48)), lineWidth: 0.9)
                                if x1 - x0 >= 36 {
                                    let labelY = h >= 12 ? oteRect.midY : max(plot.minY + 7, topY - 6)
                                    layer.draw(
                                        Text("OTE")
                                            .font(chartPrimaryAnnotationFont(weight: .semibold))
                                            .foregroundStyle(oteCol.opacity(isSelected ? 1.0 : 0.92)),
                                        at: CGPoint(x: x0 + 6, y: labelY),
                                        anchor: .leading
                                    )
                                }
                            }
                        }
                    }

                    if fs.showTrendline {
                        var guide = Path(); guide.move(to: p0); guide.addLine(to: pts[1])
                        layer.stroke(guide, with: .color(palette.canvasTextMuted.opacity(0.45)), style: StrokeStyle(lineWidth: 1, dash: [3, 3]))
                    }

                    let fibDash = fs.lineStyle.dashPattern
                    let fibW = CGFloat(max(0.5, fs.lineWidth + (isSelected ? 0.25 : 0)))
                    let fibStroke = fibDash.isEmpty
                        ? StrokeStyle(lineWidth: fibW, lineCap: .butt)
                        : StrokeStyle(lineWidth: fibW, lineCap: .butt, dash: fibDash)

                    for lv in fs.levels where lv.enabled {
                        let price = bPrice + span * lv.ratio
                        let y = snapHalf(mapper.y(forPrice: price))
                        guard y >= plot.minY - 12 && y <= plot.maxY + 12 else { continue }
                        let col = Color(hex: lv.colorHex)
                        let labelStr = fs.showPrices
                            ? "\(lv.formattedRatio) (\(PriceFormatter.format(price)))"
                            : lv.formattedRatio
                        let approxTextW = CGFloat(labelStr.count) * 6.4 + 6

                        // 1:1 user screenshot layout: clean monochrome full-left horizontal line + crisp centered right label
                        let labelAnchorX: CGFloat
                        let strokeEndX: CGFloat
                        if fs.extendMode == .right || fs.extendMode == .both {
                            labelAnchorX = plot.maxX - 8
                            strokeEndX = max(lineStartX, labelAnchorX - approxTextW - 6)
                        } else if rawRight + approxTextW + 10 <= plot.maxX {
                            labelAnchorX = rawRight + 5
                            strokeEndX = rawRight
                        } else {
                            labelAnchorX = plot.maxX - 8
                            strokeEndX = max(lineStartX, labelAnchorX - approxTextW - 6)
                        }

                        if strokeEndX > lineStartX {
                            var line = Path()
                            line.move(to: CGPoint(x: lineStartX, y: y))
                            line.addLine(to: CGPoint(x: strokeEndX, y: y))
                            layer.stroke(line, with: .color(col.opacity(isSelected ? 0.96 : 0.80)), style: fibStroke)
                        }

                        let useTrailing = (labelAnchorX >= plot.maxX - 10)
                        layer.draw(
                            Text(labelStr)
                                .font(chartPrimaryAnnotationFont(weight: .regular))
                                .monospacedDigit()
                                .foregroundStyle(col.opacity(isSelected ? 1.0 : 0.92)),
                            at: CGPoint(x: labelAnchorX, y: y),
                            anchor: useTrailing ? .trailing : .leading
                        )
                    }

                case .long, .short:
                    guard pts.count >= 3 else { break }
                    drawPositionTool(
                        layer: &layer,
                        item: d,
                        pts: pts,
                        mapper: mapper,
                        isSelected: isSelected,
                        isDraft: isDraft,
                        isHovered: isHovered
                    )

                case .measure:
                    guard pts.count >= 2 else { break }
                    drawMeasureBox(layer: &layer, a: d.points[0], b: d.points[1], mapper: mapper)

                case .select:
                    break
                }

                if d.type != .long && d.type != .short && d.type != .zoomIn && (isSelected || isDraft || isHovered) {
                    let rSize: CGFloat = isSelected ? 4.5 : 3.8
                    for pt in pts where plot.insetBy(dx: -12, dy: -12).contains(pt) {
                        let r = CGRect(x: pt.x - rSize, y: pt.y - rSize, width: rSize * 2, height: rSize * 2)
                        layer.fill(Path(ellipseIn: r), with: .color(palette.canvasBg))
                        layer.stroke(Path(ellipseIn: r), with: .color(baseColor), lineWidth: 1.8)
                    }
                }
            }
        }
        return rayTags
    }

    /// Builds TradingView-style 1-click Long/Short position points:
    /// [0] = entry left, [1] = right-edge TP (2R), [2] = right-edge SL (1R), default width = 26 bars.
    func makeDefaultPositionPoints(type: DrawingToolType, entry: DrawingPoint, mapper: ChartCoordinateMapper) -> [DrawingPoint] {
        let isLong = (type == .long)
        let entryY = mapper.y(forPrice: entry.price)
        let slOffsetPx = max(24.0, mapper.plot.height * 0.085)
        let tpOffsetPx = slOffsetPx * 2.0 // clean default 2.00R
        let tpY = isLong ? max(mapper.plot.minY + 12, entryY - tpOffsetPx) : min(mapper.plot.maxY - 12, entryY + tpOffsetPx)
        let slY = isLong ? min(mapper.plot.maxY - 12, entryY + slOffsetPx) : max(mapper.plot.minY + 12, entryY - slOffsetPx)
        let tpPrice = max(1e-9, mapper.price(forY: tpY))
        let slPrice = max(1e-9, mapper.price(forY: slY))
        let rightTime = entry.time + activePeriod.seconds * 26.0
        return [
            entry,
            DrawingPoint(time: rightTime, price: tpPrice),
            DrawingPoint(time: rightTime, price: slPrice),
        ]
    }

    func drawPositionTool(
        layer: inout GraphicsContext,
        item: ChartDrawingItem,
        pts: [CGPoint],
        mapper: ChartCoordinateMapper,
        isSelected: Bool,
        isDraft: Bool,
        isHovered: Bool
    ) {
        let isLong = (item.type == .long)
        let pEntry = pts[0], pTp = pts[1], pSl = pts[2]
        let leftX = min(pEntry.x, pTp.x)
        let rightX = max(max(pEntry.x, pTp.x), leftX + 36)
        let width = rightX - leftX
        let midX = leftX + width * 0.5
        let alphaMul: Double = isDraft ? 0.72 : 1.0

        // Match the exact silk-translucent borderless aesthetic of the V1.9 trade reference boxes on the left!
        let cs = indicatorSettings.cloudV19
        let tpFill = Color(hex: cs.profitFillHex, opacity: cs.planOpacity * alphaMul)
        let slFill = Color(hex: cs.lossFillHex, opacity: min(0.60, cs.planOpacity + 0.03) * alphaMul)

        let tpRect = CGRect(x: leftX, y: min(pEntry.y, pTp.y), width: width, height: max(2, abs(pTp.y - pEntry.y)))
        let slRect = CGRect(x: leftX, y: min(pEntry.y, pSl.y), width: width, height: max(2, abs(pSl.y - pEntry.y)))

        layer.fill(Path(tpRect), with: .color(tpFill))
        layer.fill(Path(slRect), with: .color(slFill))

        // Borderless & line-free at rest (1:1 V1.9 reference box); only show delicate frame & entry line when clicked/hovered/drafting
        if isSelected || isHovered || isDraft {
            let rimAlpha: Double = isSelected ? 0.58 : 0.30
            layer.stroke(Path(tpRect), with: .color(Color(hex: cs.profitFillHex, opacity: rimAlpha)), lineWidth: 1.0)
            layer.stroke(Path(slRect), with: .color(Color(hex: cs.lossFillHex, opacity: rimAlpha)), lineWidth: 1.0)

            var entryLine = Path()
            entryLine.move(to: CGPoint(x: leftX, y: snapHalf(pEntry.y)))
            entryLine.addLine(to: CGPoint(x: rightX, y: snapHalf(pEntry.y)))
            layer.stroke(
                entryLine,
                with: .color(palette.canvasTextSecondary.opacity((isSelected || isDraft) ? 0.72 : 0.42)),
                lineWidth: (isSelected || isDraft) ? 1.0 : 0.75
            )
        }

        // Show detail badges ONLY when clicked/selected or actively placing — zero label clutter at rest!
        if isSelected || isDraft {
            let entryP = item.points[0].price
            let tpP = item.points[1].price
            let slP = item.points[2].price
            let reward = abs(tpP - entryP)
            let risk = max(1e-9, abs(entryP - slP))
            let rr = reward / risk
            let tpPct = (reward / max(1e-9, entryP)) * 100
            let slPct = (risk / max(1e-9, entryP)) * 100

            let minBadgeX = mapper.plot.minX + 4
            func clampedX(width w: CGFloat) -> CGFloat {
                let maxBadgeX = max(minBadgeX, mapper.plot.maxX - w - 4)
                return min(max(midX - w * 0.5, minBadgeX), maxBadgeX)
            }

            let centerStr = String(format: "%@ %@ · 盈亏比 %.2fR", isLong ? "多" : "空", PriceFormatter.format(entryP), rr)
            let centerW = CGFloat(centerStr.count) * 6.5 + 14
            let centerRect = CGRect(x: clampedX(width: centerW), y: pEntry.y - 9, width: centerW, height: 18)
            layer.fill(Path(roundedRect: centerRect, cornerRadius: 4), with: .color(Color(hex: 0x1E222D).opacity(0.92 * alphaMul)))
            layer.draw(
                Text(centerStr).font(chartPrimaryAnnotationFont(weight: .semibold, design: .monospaced)).foregroundStyle(.white),
                at: CGPoint(x: centerRect.midX, y: centerRect.midY)
            )

            let tpStr = String(format: "目标 %@ (+%.2f%%)", PriceFormatter.format(tpP), tpPct)
            let tpW = CGFloat(tpStr.count) * 6.2 + 12
            let tpBadgeY = isLong ? tpRect.minY - 19 : tpRect.maxY + 3
            let tpBadge = CGRect(x: clampedX(width: tpW), y: tpBadgeY, width: tpW, height: 16)
            layer.fill(Path(roundedRect: tpBadge, cornerRadius: 3), with: .color(Color(hex: cs.profitFillHex, opacity: 0.92 * alphaMul)))
            layer.draw(
                Text(tpStr).font(chartPrimaryAnnotationFont(weight: .semibold, design: .monospaced)).foregroundStyle(.white),
                at: CGPoint(x: tpBadge.midX, y: tpBadge.midY)
            )

            let slStr = String(format: "止损 %@ (-%.2f%%)", PriceFormatter.format(slP), slPct)
            let slW = CGFloat(slStr.count) * 6.2 + 12
            let slBadgeY = isLong ? slRect.maxY + 3 : slRect.minY - 19
            let slBadge = CGRect(x: clampedX(width: slW), y: slBadgeY, width: slW, height: 16)
            layer.fill(Path(roundedRect: slBadge, cornerRadius: 3), with: .color(Color(hex: cs.lossFillHex, opacity: 0.92 * alphaMul)))
            layer.draw(
                Text(slStr).font(chartPrimaryAnnotationFont(weight: .semibold, design: .monospaced)).foregroundStyle(.white),
                at: CGPoint(x: slBadge.midX, y: slBadge.midY)
            )
        }

        // 4 TradingView precision handles shown when selected or hovered
        if isSelected || isHovered {
            let handles: [(CGPoint, Color)] = [
                (CGPoint(x: leftX, y: pEntry.y), palette.accent),
                (CGPoint(x: midX, y: pTp.y), Color(hex: cs.profitFillHex)),
                (CGPoint(x: midX, y: pSl.y), Color(hex: cs.lossFillHex)),
                (CGPoint(x: rightX, y: pEntry.y), palette.accent),
            ]
            for (pt, col) in handles where mapper.plot.insetBy(dx: -12, dy: -12).contains(pt) {
                let r = CGRect(x: pt.x - 4.5, y: pt.y - 4.5, width: 9, height: 9)
                layer.fill(Path(ellipseIn: r), with: .color(palette.canvasBg))
                layer.stroke(Path(ellipseIn: r), with: .color(col), lineWidth: 1.8)
            }
        }
    }

    func drawQuickMeasure(ctx: inout GraphicsContext, start: DrawingPoint, end: DrawingPoint, mapper: ChartCoordinateMapper) {
        ctx.drawLayer { layer in
            layer.clip(to: Path(mapper.plot))
            drawMeasureBox(layer: &layer, a: start, b: end, mapper: mapper)
        }
    }

    func drawMeasureBox(layer: inout GraphicsContext, a: DrawingPoint, b: DrawingPoint, mapper: ChartCoordinateMapper) {
        let p0 = CGPoint(x: mapper.x(atTime: a.time), y: mapper.y(forPrice: a.price))
        let p1 = CGPoint(x: mapper.x(atTime: b.time), y: mapper.y(forPrice: b.price))
        let rect = CGRect(x: min(p0.x, p1.x), y: min(p0.y, p1.y), width: max(1, abs(p1.x - p0.x)), height: max(1, abs(p1.y - p0.y)))
        let diff = b.price - a.price
        let pct = (b.price / max(1e-9, a.price) - 1) * 100
        let col = pct >= 0 ? palette.bull : palette.bear

        layer.fill(Path(rect), with: .color(col.opacity(0.14)))
        layer.stroke(Path(rect), with: .color(col.opacity(0.75)), lineWidth: 1)

        // TradingView-style center cross arrows inside ruler
        var cross = Path()
        cross.move(to: CGPoint(x: rect.minX, y: rect.midY)); cross.addLine(to: CGPoint(x: rect.maxX, y: rect.midY))
        cross.move(to: CGPoint(x: rect.midX, y: rect.minY)); cross.addLine(to: CGPoint(x: rect.midX, y: rect.maxY))
        layer.stroke(cross, with: .color(col.opacity(0.55)), style: StrokeStyle(lineWidth: 1, dash: [3, 3]))

        let barsDelta = Int(round(abs(b.time - a.time) / activePeriod.seconds))
        let durText = PriceFormatter.formatDuration(abs(b.time - a.time))
        let line1 = String(format: "%@ (%+.2f%%)", (diff >= 0 ? "+" : "") + PriceFormatter.format(diff), pct)
        let line2 = "\(barsDelta) 根 K 线 · \(durText)"
        let cardW = max(CGFloat(line1.count) * 6.5, CGFloat(line2.count) * 6.5) + 18
        let cardH: CGFloat = 34
        let cardY = p1.y < p0.y
            ? max(mapper.plot.minY + 6, rect.minY - cardH - 6)
            : min(mapper.plot.maxY - cardH - 6, rect.maxY + 6)
        let cardX = min(max(rect.midX - cardW * 0.5, mapper.plot.minX + 6), mapper.plot.maxX - cardW - 6)
        let card = CGRect(x: cardX, y: cardY, width: cardW, height: cardH)
        layer.fill(Path(roundedRect: card, cornerRadius: 5), with: .color(col))
        layer.draw(
            Text(line1).font(chartPrimaryAnnotationFont(weight: .bold, design: .monospaced)).foregroundStyle(.white),
            at: CGPoint(x: card.midX, y: card.minY + 10)
        )
        layer.draw(
            Text(line2).font(chartAnnotationFont(9.5, weight: .medium, design: .monospaced)).foregroundStyle(.white.opacity(0.92)),
            at: CGPoint(x: card.midX, y: card.minY + 24)
        )
    }

    /// Renders paper trades in the exact clean style of the TradingView Measure tool (`drawMeasureBox`):
    /// entry -> exit translucent box, center dashed crosshairs, entry/exit anchor dots, and a centered summary pill.
    func drawPaperTradeBoxes(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper) {
        let plot = mapper.plot
        let visLeft = mapper.time(atX: plot.minX) - activePeriod.seconds * 4
        let visRight = mapper.time(atX: plot.maxX) + activePeriod.seconds * 4
        let fallbackTime = activeBars.last?.time ?? 0
        let fallbackPrice = activeBars.last?.close ?? 0

        func estWidth(_ text: String, ascii: CGFloat, cjk: CGFloat) -> CGFloat {
            text.unicodeScalars.reduce(0) { $0 + ($1.value > 0x2E7F ? cjk : ascii) }
        }

        func reasonLabel(_ raw: String?) -> String {
            switch raw?.lowercased() {
            case "target": return "止盈"
            case "backstop", "stop", "stop_loss": return "止损"
            case "breakeven", "be": return "保本"
            case "manual": return "手动"
            case "timeout", "expired": return "到期"
            default: return ""
            }
        }

        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))
            for t in paperTrades {
                guard t.entryTime > 0, t.entry > 0 else { continue }
                let isClosed = (t.exitTime != nil)
                let endT = t.exitTime ?? max(t.entryTime, fallbackTime)
                let endP = t.exitPrice ?? (isClosed ? (t.target ?? t.entry) : (fallbackPrice > 0 ? fallbackPrice : t.entry))
                guard max(t.entryTime, endT) >= visLeft && min(t.entryTime, endT) <= visRight else { continue }

                let x0 = mapper.x(atTime: t.entryTime)
                let rawX1 = mapper.x(atTime: endT)
                let minBoxW = max(mapper.spacing * 1.4, 18.0)
                let x1 = abs(rawX1 - x0) < minBoxW ? (x0 + minBoxW) : rawX1
                let y0 = mapper.y(forPrice: t.entry)
                let y1 = mapper.y(forPrice: endP)
                let rect = CGRect(
                    x: min(x0, x1),
                    y: min(y0, y1),
                    width: max(2, abs(x1 - x0)),
                    height: max(2, abs(y1 - y0))
                )

                let directionalPct = t.netBp.map { $0 / 100.0 } ?? ((endP - t.entry) * Double(t.side) / max(1e-9, t.entry) * 100.0)
                let isProfit = (t.pnl ?? ((endP - t.entry) * Double(t.side))) >= 0
                let col = isProfit ? palette.bull : palette.bear

                layer.fill(Path(rect), with: .color(col.opacity(t.isSelected ? 0.16 : 0.12)))
                layer.stroke(Path(rect), with: .color(col.opacity(t.isSelected ? 0.90 : 0.72)), lineWidth: t.isSelected ? 1.4 : 1.0)

                var cross = Path()
                cross.move(to: CGPoint(x: rect.minX, y: rect.midY)); cross.addLine(to: CGPoint(x: rect.maxX, y: rect.midY))
                cross.move(to: CGPoint(x: rect.midX, y: rect.minY)); cross.addLine(to: CGPoint(x: rect.midX, y: rect.maxY))
                layer.stroke(cross, with: .color(col.opacity(0.55)), style: StrokeStyle(lineWidth: 1, dash: [3, 3]))

                // Crisp entry & exit anchor dots
                let dotR: CGFloat = 3.2
                let entryDot = CGRect(x: x0 - dotR, y: y0 - dotR, width: dotR * 2, height: dotR * 2)
                layer.fill(Path(ellipseIn: entryDot), with: .color(col))
                layer.stroke(Path(ellipseIn: entryDot), with: .color(palette.canvasBg), lineWidth: 1.2)
                if isClosed {
                    let exitDotX = abs(rawX1 - x0) < 2.0 ? x0 : rawX1
                    let exitDot = CGRect(x: exitDotX - dotR, y: y1 - dotR, width: dotR * 2, height: dotR * 2)
                    layer.fill(Path(ellipseIn: exitDot), with: .color(palette.canvasBg))
                    layer.stroke(Path(ellipseIn: exitDot), with: .color(col), lineWidth: 1.6)
                }

                // Centered summary pill matching the Measure tool exactly
                let dirLabel = t.side >= 0 ? "多" : "空"
                let mainVal = t.pnlText ?? (isClosed ? "" : "持仓中")
                let line1 = mainVal.isEmpty
                    ? String(format: "%@ (%+.2f%%)", dirLabel, directionalPct)
                    : String(format: "%@ %@ (%+.2f%%)", dirLabel, mainVal, directionalPct)
                let durText = PriceFormatter.formatDuration(max(0, endT - t.entryTime))
                let rText = reasonLabel(t.reason)
                let tail = rText.isEmpty ? durText : "\(durText) · \(rText)"
                let line2 = "\(PriceFormatter.format(t.entry)) → \(PriceFormatter.format(endP)) · \(tail)"

                let cardW = max(estWidth(line1, ascii: 6.3, cjk: 10.5), estWidth(line2, ascii: 6.0, cjk: 10.0)) + 18
                let cardH: CGFloat = 34
                let cardY = y1 < y0
                    ? max(plot.minY + 6, rect.minY - cardH - 6)
                    : min(plot.maxY - cardH - 6, rect.maxY + 6)
                let cardX = min(max(rect.midX - cardW * 0.5, plot.minX + 6), plot.maxX - cardW - 6)
                let card = CGRect(x: cardX, y: cardY, width: cardW, height: cardH)
                layer.fill(Path(roundedRect: card, cornerRadius: 5), with: .color(col))
                layer.draw(
                    Text(line1).font(chartPrimaryAnnotationFont(weight: .bold, design: .monospaced)).foregroundStyle(.white),
                    at: CGPoint(x: card.midX, y: card.minY + 10)
                )
                layer.draw(
                    Text(line2).font(chartAnnotationFont(9.5, weight: .medium, design: .monospaced)).foregroundStyle(.white.opacity(0.92)),
                    at: CGPoint(x: card.midX, y: card.minY + 24)
                )
            }
        }
    }

}

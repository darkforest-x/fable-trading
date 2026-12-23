import SwiftUI

/// One geometry pass for painting and hit testing. Offscreen labels stay in
/// the plot, while each in-range horizontal line keeps its actual price.
struct PaperChartLayout {
    struct Row: Identifiable {
        let id: PaperLevel
        let price: Decimal
        let y: CGFloat
        var rect: CGRect
        let edge: String
        var detailed: Bool
        var inRange: Bool { edge.isEmpty }
    }

    var rows: [Row]
    let plot: CGRect

    init(_ position: PaperChartPosition, mapper: ChartCoordinateMapper, topInset: CGFloat = 48,
         drag: PaperChartDrag? = nil, pointer: CGPoint? = nil) {
        let plot = mapper.plot
        self.plot = plot
        let levels = position.levels
        let height = min(23, max(12, (plot.height - 10) / CGFloat(levels.count) - 2))
        let gap = height + 2
        let spare = max(0, plot.height - gap * CGFloat(levels.count))
        let top = plot.minY + min(spare * 0.86, topInset) + height / 2
        let bottom = plot.maxY - min(spare * 0.14, 12) - height / 2
        let right = plot.maxX - TradeReferenceBox.axisInset
        let available = max(0, right - plot.minX - 4)
        var sorted = levels.map { level -> Row in
            let price = drag.flatMap { $0.level == level ? $0.preview : nil } ?? position.price(level)
            let y = mapper.y(forPrice: NSDecimalNumber(decimal: price).doubleValue)
            let edge = y < plot.minY ? "↑" : y > plot.maxY ? "↓" : ""
            let width = min(available, level == .entry ? 122 : 100)
            let rect = CGRect(x: right - width, y: y - height / 2, width: width, height: height)
            return Row(id: level, price: price, y: y, rect: rect, edge: edge, detailed: false)
        }.sorted { $0.y < $1.y }
        var next = top
        for i in sorted.indices {
            let last = bottom - CGFloat(sorted.count - i - 1) * gap
            let center = min(last, max(next, sorted[i].y))
            var row = sorted[i]
            row.rect.origin.y = center - height / 2
            // Expand toward the left, leaving the axis edge and drag anchor fixed.
            if drag != nil || pointer.map(row.rect.contains) == true {
                let width = min(available, row.id == .entry ? 304 : row.id == .stop ? 175 : 224)
                row.rect.origin.x = right - width
                row.rect.size.width = width
                row.detailed = true
            }
            sorted[i] = row
            next = center + gap
        }
        rows = sorted
    }

    func hit(_ point: CGPoint) -> Row? {
        guard plot.contains(point) else { return nil }
        if let row = rows.first(where: { $0.rect.contains(point) }) {
            return row.id == .entry ? nil : row
        }
        return rows.filter { $0.inRange && $0.id != .entry && abs($0.y - point.y) <= 4 }
            .min { abs($0.y - point.y) < abs($1.y - point.y) }
    }
}

struct PaperChartDrag {
    let id, revision: String
    let level: PaperLevel
    let origin: CGPoint
    let offset: CGFloat
    var preview: Decimal
    var outside = false

    init(row: PaperChartLayout.Row, point: CGPoint, position: PaperChartPosition) {
        id = position.id
        revision = position.revision
        level = row.id
        origin = point
        // Displaced badges should not jump on mouse down. For a price beyond
        // the viewport, pulling the badge into the plot picks the cursor price.
        offset = row.inRange && abs(point.y - row.y) < 14 ? point.y - row.y : 0
        preview = row.price
    }

    mutating func update(_ point: CGPoint, mapper: ChartCoordinateMapper, position: PaperChartPosition) {
        guard mapper.plot.contains(point), let price = position.rounded(mapper.price(forY: point.y - offset)) else {
            outside = true
            return
        }
        outside = false
        preview = abs(origin.y - point.y) < 3 ? position.price(level) : price
    }
}

/// Native implementation of Stitch screen be8f43f8745a40bba0098c61de7772a9.
struct PaperPositionOverlay: View {
    let position: PaperChartPosition
    let session: PaperChartSession
    let mapper: ChartCoordinateMapper
    let palette: TerminalPalette
    let latest: Decimal?
    let topInset: CGFloat
    let showBox: Bool
    let pointer: CGPoint?

    var body: some View {
        let drag = session.drag ?? session.liveReview?.positionDrag
        let live = session.context?.account.isPaper == false
        let layout = PaperChartLayout(position, mapper: mapper, topInset: topInset, drag: drag, pointer: pointer)
        let fresh = session.fresh(position)
        let error = drag.flatMap { $0.outside ? "已移出图表，松开取消" : position.reason($0.level, price: $0.preview) }
        let estimate = fresh && error == nil && layout.rows.contains(where: \.detailed)
            ? position.estimate(moving: drag?.level, price: drag?.preview) : nil
        let box = showBox && error == nil ? layout.referenceBox(long: position.long) : nil
        let pnl = position.floatingPnL(at: latest ?? position.mark)
        ZStack(alignment: .topLeading) {
            Canvas { ctx, _ in
                ctx.clip(to: Path(mapper.plot))
                box?.draw(in: &ctx, palette: palette)
                for row in layout.rows where row.inRange {
                    let active = row.id == drag?.level || row.id == session.hover
                    let color = tint(row.id)
                    var path = Path()
                    let y = floor(row.y) + 0.5
                    path.move(to: CGPoint(x: mapper.plot.minX, y: y))
                    path.addLine(to: CGPoint(x: mapper.plot.maxX, y: y))
                    ctx.stroke(path, with: .color(color.opacity(active ? 1 : 0.4)),
                               style: StrokeStyle(lineWidth: active ? 1.6 : 1, dash: row.id == .entry ? [] : [5, 4]))
                    if abs(row.rect.midY - y) > 1 {
                        var link = Path()
                        link.move(to: CGPoint(x: row.rect.maxX, y: row.rect.midY))
                        link.addLine(to: CGPoint(x: row.rect.maxX + 12, y: y))
                        ctx.stroke(link, with: .color(color.opacity(0.85)), lineWidth: 1)
                    }
                }
            }
            ForEach(layout.rows) { row in
                let color = tint(row.id)
                let active = drag?.level == row.id || session.hover == row.id
                HStack(spacing: 5) {
                    if !row.edge.isEmpty { Text(row.edge).foregroundStyle(color) }
                    if row.id == .entry {
                        if session.showAll || layout.rows.contains(where: { !$0.inRange }) {
                            Image(systemName: session.showAll ? "arrow.down.right.and.arrow.up.left" : "arrow.up.left.and.arrow.down.right")
                                .font(.system(size: 10)).foregroundStyle(color)
                        }
                        Text((live ? "LIVE " : "") + (position.long ? "▲" : "▼")).foregroundStyle(color)
                            .accessibilityLabel((live ? "实盘" : "模拟") + (position.long ? "多仓" : "空仓"))
                        if row.detailed || !fresh || !row.inRange {
                            Text(DesktopOrder.format(row.price, digits: max(2, -position.tick.exponent + 2)))
                                .foregroundStyle(palette.canvasTextPrimary)
                        }
                        if fresh {
                            Text(pnl.formatted(.number.precision(.fractionLength(2)).sign(strategy: .always())) + " U")
                                .foregroundStyle(pnl > 0 ? palette.bull : pnl < 0 ? palette.bear : palette.canvasTextSecondary)
                            if let estimate, let total = estimate.total, row.rect.width > 235 {
                                Rectangle().fill(palette.canvasHairline).frame(width: 1, height: 12)
                                ProtectionLabel(amount: total, ratio: estimate.ratio, palette: palette, aggregate: true)
                            }
                        } else {
                            Image(systemName: "clock").foregroundStyle(palette.warn).accessibilityLabel("待同步")
                        }
                    } else {
                        if row.detailed || session.saving == row.id {
                            Image(systemName: session.saving == row.id ? "clock" : "arrow.up.and.down")
                                .font(.system(size: 10, weight: .semibold))
                                .foregroundStyle(active ? color : palette.canvasTextSecondary)
                        }
                        if case .target(let i) = row.id {
                            Text("TP\(i + 1)").foregroundStyle(color)
                        } else {
                            Text("SL").foregroundStyle(color)
                        }
                        Text(row.price.description).foregroundStyle(palette.canvasTextPrimary)
                        if drag?.level == row.id, let error {
                            Image(systemName: "exclamationmark.triangle").foregroundStyle(palette.warn)
                                .accessibilityLabel(error)
                        } else if let estimate, row.rect.width > 145 {
                            if row.id == .stop, let stop = estimate.stop {
                                ProtectionLabel(amount: stop.amount, ratio: nil, palette: palette)
                            } else if case .target(let i) = row.id, let leg = estimate.targets[i] {
                                ProtectionLabel(amount: leg.amount, ratio: leg.ratio, palette: palette)
                            }
                        }
                    }
                }
                .font(.system(size: 11, weight: .semibold)).monospacedDigit()
                .lineLimit(1).minimumScaleFactor(0.68)
                .padding(.horizontal, 5)
                .frame(height: row.rect.height)
                .background(palette.canvasBg)
                .overlay(RoundedRectangle(cornerRadius: 4).fill(color.opacity(active ? 0.15 : 0)))
                .clipShape(RoundedRectangle(cornerRadius: 4))
                .frame(width: row.rect.width, alignment: .trailing)
                .accessibilityElement(children: .combine)
                .accessibilityIdentifier("paper." + row.id.title)
                .accessibilityHint(row.id == .entry ? "查看全部保护价" :
                    live ? "上下拖动，松开后确认实盘修改" : "上下拖动，松开保存，Esc 取消")
                .position(x: row.rect.midX, y: row.rect.midY)
            }
        }
        .allowsHitTesting(false)
    }

    private func tint(_ level: PaperLevel) -> Color {
        switch level {
        case .entry: return .blue
        case .stop: return palette.bear
        case .target: return palette.bull
        }
    }
}

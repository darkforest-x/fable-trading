import SwiftUI

/// Stitch 14b07ebfc59e4a378017a479beca3ab8. A visual projection of order
/// levels only. It has no drawing identity, hit region or price-scale inputs.
struct TradeReferenceBox {
    // Reserve the narrow alert button strip along the price axis.
    static let axisInset: CGFloat = 26
    let reward: CGRect?
    let risk: CGRect?

    init(plot: CGRect, right: CGFloat, long: Bool, entryY: CGFloat, stopY: CGFloat?, targetY: CGFloat?) {
        let width = min(100, max(56, plot.width * 0.14), max(0, plot.width - Self.axisInset - 6))
        let end = min(plot.maxX - 6, max(plot.minX + 6 + width, right))
        func region(to y: CGFloat?, profitable: Bool) -> CGRect? {
            guard let y, y.isFinite, entryY.isFinite, width > 0 else { return nil }
            let gainHeight = long ? entryY - y : y - entryY
            guard profitable ? gainHeight > 0 : gainHeight < 0 else { return nil }
            let top = max(plot.minY, min(entryY, y))
            let bottom = min(plot.maxY, max(entryY, y))
            guard bottom > top else { return nil }
            return CGRect(x: end - width, y: top, width: width, height: bottom - top)
        }
        reward = region(to: targetY, profitable: true)
        // A trailing stop can cross the cost line. Never cover locked profit in red.
        risk = region(to: stopY, profitable: false)
    }

    func draw(in context: inout GraphicsContext, palette: TerminalPalette) {
        // Keep the outline legible where an opposite strategy zone lies underneath.
        func drawBand(_ rect: CGRect, fill: Color, edge: Color) {
            let path = Path(rect)
            context.fill(path, with: .color(palette.canvasBg.opacity(0.12)))
            context.fill(path, with: .color(fill))
            context.stroke(path, with: .color(edge.opacity(0.52)), lineWidth: 0.7)
        }
        if let reward { drawBand(reward, fill: palette.v19ProfitFill, edge: palette.bull) }
        if let risk { drawBand(risk, fill: palette.v19LossFill, edge: palette.bear) }
    }
}

extension ChartOrderLayout {
    func referenceBox(mapper: ChartCoordinateMapper, automaticTarget: Decimal? = nil) -> TradeReferenceBox? {
        guard let entry = rows.first(where: { $0.id == .limit || $0.id == .market || $0.id == .pending }) else { return nil }
        let stop = rows.first { $0.id == .stop }
        let target = rows.first { $0.id == .target(0) }
        guard stop != nil || target != nil else { return nil }
        // An implicit target still has a projected trigger while the entry's
        // TP handle is available. The second target keeps its own dashed line.
        let targetY = target?.y ?? automaticTarget.map { mapper.y(forPrice: NSDecimalNumber(decimal: $0).doubleValue) }
        let right = mapper.plot.maxX - TradeReferenceBox.axisInset
        return .init(plot: mapper.plot, right: right, long: entry.level.long,
                     entryY: entry.y, stopY: stop?.y, targetY: targetY)
    }
}

extension PaperChartLayout {
    func referenceBox(long: Bool) -> TradeReferenceBox? {
        guard let entry = rows.first(where: { $0.id == .entry }) else { return nil }
        let stop = rows.first { $0.id == .stop }
        // Rows are sorted by screen y. Select the next unfilled tier by index.
        let next = rows.compactMap { row -> (Int, CGFloat)? in
            guard case .target(let index) = row.id else { return nil }
            return (index, row.y)
        }.min { $0.0 < $1.0 }
        return .init(plot: plot, right: plot.maxX - TradeReferenceBox.axisInset, long: long,
                     entryY: entry.y, stopY: stop?.y, targetY: next?.1)
    }
}

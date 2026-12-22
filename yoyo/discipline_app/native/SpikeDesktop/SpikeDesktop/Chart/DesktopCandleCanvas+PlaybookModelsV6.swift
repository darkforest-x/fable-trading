import SwiftUI

extension DesktopCandleCanvas {
    /// The circle is the original quote, never the earlier signal or a later exit.
    func drawV6Receipts(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper) {
        let quotes = PlaybookModelV6Engine.marks(symbol: symbol, period: period, bars: bars,
                                                cutoff: Date().timeIntervalSince1970)
        guard !quotes.isEmpty else { return }
        let plot = mapper.plot
        let headerHeight: CGFloat = config.wrappedValue.indicatorsExpanded ? 155 : 60
        var placed = [
            CGRect(x: plot.minX, y: plot.minY, width: 350, height: headerHeight),
            CGRect(x: plot.maxX - 382, y: plot.minY, width: 382,
                   height: config.wrappedValue.playbookHudCollapsed ? 44 : 114)
        ]
        var lastLabel: [String: CGFloat] = [:]
        ctx.drawLayer { layer in
            layer.clip(to: Path(mapper.plot))
            for mark in quotes.sorted(by: { $0.quote.funded && !$1.quote.funded }) {
                let row = mark.quote
                let point = CGPoint(x: mapper.x(forBarPos: CGFloat(mark.bar)), y: mapper.y(forPrice: row.price))
                guard mapper.plot.contains(point) else { continue }
                let ink = row.long ? Color(hex: 0x34D399) : Color(hex: 0xF05265)
                let radius: CGFloat = row.funded ? 4 : 3
                let dot = Path(ellipseIn: CGRect(x: point.x - radius, y: point.y - radius,
                                                 width: 2 * radius, height: 2 * radius))
                layer.fill(dot, with: .color(row.funded ? ink : palette.canvasBg))
                layer.stroke(dot, with: .color(row.funded ? palette.canvasBg : ink), lineWidth: 1.4)
                guard controller.spacing >= 2.2 else { continue }
                let name = row.model + (row.long ? " 多" : " 空")
                if !row.funded, let previous = lastLabel[name], abs(previous - point.x) < 110 { continue }
                let label = name + (row.funded ? " · 模拟 " + PriceFormatter.format(row.price) : " · 候选")
                let text = layer.resolve(Text(label).font(chartAnnotationFont(10, weight: .semibold)).foregroundStyle(ink))
                let size = text.measure(in: CGSize(width: 172, height: 20))
                let w = size.width + 12, h = size.height + 6
                let x = min(max(mapper.plot.minX, point.x - w / 2), mapper.plot.maxX - w)
                for offset: CGFloat in [18, -18, 43, -43] {
                    let dy = row.long ? offset : -offset
                    let rect = CGRect(x: x, y: point.y + dy - (dy < 0 ? h : 0), width: w, height: h)
                    guard mapper.plot.contains(rect), !placed.contains(where: { $0.intersects(rect) }) else { continue }
                    placed.append(rect.insetBy(dx: -2, dy: -2))
                    lastLabel[name] = point.x
                    var line = Path()
                    line.move(to: CGPoint(x: point.x, y: point.y + (dy > 0 ? radius : -radius)))
                    line.addLine(to: CGPoint(x: point.x, y: dy > 0 ? rect.minY : rect.maxY))
                    layer.stroke(line, with: .color(ink.opacity(0.65)), lineWidth: 1)
                    let pill = Path(roundedRect: rect, cornerRadius: 4)
                    layer.fill(pill, with: .color(palette.canvasBg.opacity(0.94)))
                    layer.stroke(pill, with: .color(ink.opacity(0.5)), lineWidth: 0.8)
                    layer.draw(text, at: CGPoint(x: rect.midX, y: rect.midY))
                    break
                }
            }
        }
    }
}

import SwiftUI

/// A read-only underlay. A profile always belongs to its NY session, including 23/25-hour days.
enum TPOChartOverlay {
    /// Reject a stale frame during replay seek instead of clipping a future distribution into the past.
    static func interval(_ profile: SpikeTPOProfile, cutoff: Double?) -> Range<Double>? {
        guard !profile.hasGap, profile.observedBars > 0 else { return nil }
        let end = profile.startTime + Double(profile.observedBars) * SpikeTPOProfileEngine.sourcePeriodSeconds
        guard end <= profile.endTime, end <= (cutoff ?? .infinity) else { return nil }
        return profile.startTime..<end
    }

    static func draw(
        ctx: inout GraphicsContext, mapper: ChartCoordinateMapper,
        profiles: [SpikeTPOProfile], cutoff: Double?,
        heatmap: Bool, singlePrints: Bool, valueMigration: Bool,
        palette: TerminalPalette, font: Font, legendHeight: CGFloat = 0
    ) {
        guard heatmap || singlePrints || valueMigration, !profiles.isEmpty else { return }
        let plot = mapper.plot
        let cyan = Color(hex: palette.darkCanvas ? 0x00BED2 : 0x008696)
        let amber = Color(hex: palette.darkCanvas ? 0xF5AD42 : 0xBA6A00)
        let violet = Color(hex: palette.darkCanvas ? 0xB39AFB : 0x7050BC)
        var layer = ctx
        layer.clip(to: Path(plot))
        for profile in profiles {
            guard let span = interval(profile, cutoff: cutoff) else { continue }
            // Candle timestamps denote opens. Align session edges to the spaces between candle centers.
            let x0 = mapper.x(atTime: span.lowerBound) - mapper.spacing * 0.5
            let x1 = mapper.x(atTime: span.upperBound) - mapper.spacing * 0.5
            guard x0 < plot.maxX, x1 > plot.minX, x1 > x0 else { continue }
            let width = x1 - x0
            let highY = mapper.y(forPrice: profile.highPrice)
            let lowY = mapper.y(forPrice: profile.lowPrice)
            let bounds = CGRect(x: x0, y: highY, width: width, height: max(0.5, lowY - highY))
            guard bounds.intersects(plot) else { continue }
            if heatmap {
                drawHeatmap(&layer, profile: profile, mapper: mapper, bounds: bounds, ink: cyan)
            }
            if singlePrints {
                for run in profile.singlePrintRanges {
                    let top = mapper.y(forPrice: profile.binUpperEdge(run.upperBin))
                    let bottom = mapper.y(forPrice: profile.binLowerEdge(run.lowerBin))
                    let band = CGRect(x: x0, y: top, width: width, height: max(0.5, bottom - top))
                    layer.fill(Path(band), with: .color(amber.opacity(0.16)))
                    layer.stroke(Path(band), with: .color(amber.opacity(0.68)), lineWidth: 0.75)
                }
            }
            if valueMigration {
                let poc = mapper.y(forPrice: profile.pocPrice)
                let vaTop = mapper.y(forPrice: profile.valueAreaHigh)
                let vaBottom = mapper.y(forPrice: profile.valueAreaLow)
                var edges = Path()
                for y in [vaTop, vaBottom] {
                    edges.move(to: CGPoint(x: x0, y: y))
                    edges.addLine(to: CGPoint(x: x1, y: y))
                }
                layer.stroke(edges, with: .color(violet.opacity(0.65)),
                             style: StrokeStyle(lineWidth: 0.85, dash: [3, 3]))
                var control = Path()
                if let migration = profile.migration {
                    control.move(to: CGPoint(x: x0, y: mapper.y(forPrice: migration.previousPOC)))
                    control.addLine(to: CGPoint(x: x0, y: poc))
                } else {
                    control.move(to: CGPoint(x: x0, y: poc))
                }
                control.addLine(to: CGPoint(x: x1, y: poc))
                let style = StrokeStyle(lineWidth: 1.25, dash: profile.isForming ? [6, 2] : [])
                layer.stroke(control, with: .color(violet.opacity(0.92)), style: style)
            }
            if width >= 55 && (valueMigration || heatmap || !profile.singlePrintRanges.isEmpty) {
                drawCaption(&layer, profile: profile, bounds: bounds, plot: plot,
                            migration: valueMigration, palette: palette, font: font,
                            ink: valueMigration ? violet : (heatmap ? cyan : amber), legendHeight: legendHeight)
            }
        }
    }

    private static func drawHeatmap(
        _ layer: inout GraphicsContext, profile: SpikeTPOProfile,
        mapper: ChartCoordinateMapper, bounds: CGRect, ink: Color
    ) {
        let peak = max(1, profile.binCounts[profile.pocIndex])
        let x = bounds.minX
        // Anchor both length and intensity to the same day's peak, independent of viewport clipping.
        for (i, count) in profile.binCounts.enumerated() where count > 0 {
            let top = mapper.y(forPrice: profile.binUpperEdge(i))
            let bottom = mapper.y(forPrice: profile.binLowerEdge(i))
            let ratio = Double(count) / Double(peak)
            let gap: CGFloat = bottom - top >= 3 ? 0.6 : 0
            let rect = CGRect(x: x, y: top, width: bounds.width * 0.86 * ratio,
                              height: max(0.25, bottom - top - gap))
            if rect.intersects(mapper.plot) {
                layer.fill(Path(rect), with: .color(ink.opacity(0.04 + 0.25 * ratio)))
            }
        }
    }

    private static func drawCaption(
        _ layer: inout GraphicsContext, profile: SpikeTPOProfile,
        bounds: CGRect, plot: CGRect, migration: Bool, palette: TerminalPalette, font: Font, ink: Color,
        legendHeight: CGFloat
    ) {
        let visible = bounds.intersection(plot)
        guard visible.width >= 55 else { return }
        let date = "NY " + profile.dayKey.suffix(5).replacingOccurrences(of: "-", with: "/")
        let state = profile.isForming ? "形成中" : ""
        var labels = [String]()
        if migration, let move = profile.migration, let change = move.pocChangePercent {
            let va: String
            switch move.direction {
            case .up: va = "VA 上移"
            case .down: va = "VA 下移"
            case .overlap: va = "VA 重叠"
            }
            let poc = String(format: "POC %+.2f%%", change)
            labels.append(contentsOf: ["\(date)  ·  \(va)  ·  \(poc)", "\(va)  ·  \(poc)", va])
        } else {
            labels.append(date)
        }
        if !state.isEmpty {
            labels = labels.map { $0 + "  ·  " + state } + [state]
        }
        // Keep text outside the day's traded range, and drop detail before adjacent captions collide.
        for label in labels {
            let text = layer.resolve(Text(verbatim: label).font(font).monospacedDigit().foregroundStyle(ink))
            let size = text.measure(in: CGSize(width: 600, height: 32))
            guard size.width + 16 <= visible.width else { continue }
            let topInset = visible.minX < plot.minX + 420 ? legendHeight : 0
            let y = bounds.minY - size.height - 10
            let limit = plot.minY + topInset + 4
            let origin = CGPoint(x: visible.minX + 4, y: y >= limit ? y : bounds.maxY + 6)
            let badge = CGRect(origin: origin, size: CGSize(width: size.width + 8, height: size.height + 4))
            guard badge.minY >= limit, plot.contains(badge) else { return }
            let pill = Path(roundedRect: badge, cornerRadius: 3)
            layer.fill(pill, with: .color(palette.canvasBg.opacity(0.94)))
            layer.stroke(pill, with: .color(ink.opacity(0.40)), lineWidth: 0.6)
            layer.draw(text, at: CGPoint(x: badge.midX, y: badge.midY))
            return
        }
    }
}

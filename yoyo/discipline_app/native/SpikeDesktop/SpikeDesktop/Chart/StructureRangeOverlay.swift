import SwiftUI

/// Apply color after projection. Each chronological series has its own most recent
/// pair, even with price tags off or a separate Monday layer over the structure.
struct RangeExtensionInk {
    static let storageKey = "spike.desktop.range.unified1618"
    private let enabled: Bool
    private var latest: [Substring: String] = [:]

    init(lines: [ChartLineItem], enabled: Bool) {
        self.enabled = enabled
        guard enabled else { return }
        for line in lines where line.id.hasSuffix("-u1618") {
            latest[line.id.prefix { $0 != "-" }] = line.id
        }
    }

    func colors(for item: ChartLineItem) -> (stroke: Color, axis: Color?) {
        guard enabled, item.id.hasSuffix("-u1618") || item.id.hasSuffix("-l1618"),
              let last = latest[item.id.prefix { $0 != "-" }] else {
            return (item.color, item.axisPriceColor)
        }
        let base = item.id.hasSuffix("-u1618") ? TerminalPalette.dark.monday1618Upper
                                               : TerminalPalette.dark.monday1618Lower
        let current = item.id.dropLast(6) == last.dropLast(6)
        return (current ? base : base.opacity(0.36), item.axisPriceColor.map { _ in base })
    }
}

// Shared foreground strokes and axis tags. Each model still owns its prices and time anchors.
struct ChartRangeStyle {
    var boundary: Color
    let upper: Color
    let lower: Color
    var boundaryWidth: CGFloat
    var extensionWidth: CGFloat
    let boundaryOpacity: Double
    let extensionOpacity: Double

    init(palette: TerminalPalette, cloudWidth: CGFloat?, latest: Bool) {
        if let cloudWidth {
            boundary = palette.v19ExtremaLine
            upper = palette.v19FibLine
            lower = palette.v19FibLine
            boundaryWidth = cloudWidth
            extensionWidth = cloudWidth
            boundaryOpacity = latest ? 0.90 : 0.65
            extensionOpacity = latest ? 0.92 : 0.72
        } else {
            boundary = palette.mondayRange
            upper = palette.monday1618Upper
            lower = palette.monday1618Lower
            boundaryWidth = latest ? 1 : 0.8
            extensionWidth = latest ? 1.4 : 0.9
            boundaryOpacity = latest ? 1 : 0.36
            extensionOpacity = latest ? 1 : 0.36
        }
    }

    func append(to lines: inout [ChartLineItem], id: String,
                high: Double, low: Double, upperPrice: Double, lowerPrice: Double,
                highTime: Double, lowTime: Double, ready: Double, end: Double?,
                bounds: Bool, extensions: Bool, tags: Bool) {
        func add(_ suffix: String, _ title: String, _ price: Double, _ from: Double,
                 _ tint: Color, _ opacity: Double, _ width: CGFloat) {
            lines.append(ChartLineItem(
                id: id + "-" + suffix, title: title, price: price, color: tint.opacity(opacity),
                startTime: from, endTime: end, lineWidth: width, showLabel: false,
                axisPriceColor: tags ? tint : nil
            ))
        }
        if extensions { add("u1618", "上 1.618", upperPrice, ready, upper, extensionOpacity, extensionWidth) }
        if bounds {
            add("hi", "区间高", high, highTime, boundary, boundaryOpacity, boundaryWidth)
            add("lo", "区间低", low, lowTime, boundary, boundaryOpacity, boundaryWidth)
        }
        if extensions { add("l1618", "下 1.618", lowerPrice, ready, lower, extensionOpacity, extensionWidth) }
    }
}

// Spike Stitch board 68246f130b7e48d98fef32f8ec9410d5 (project 8978791379095391159).
// Geometry is computed from closed candles. The viewport only chooses which ranges to paint.
enum StructureRangeOverlay {
    static func lastReady(in ranges: [StructureRange], at time: Double) -> Int? {
        var lo = 0, hi = ranges.count
        while lo < hi {
            let mid = (lo + hi) / 2
            if ranges[mid].readyTime <= time { lo = mid + 1 } else { hi = mid }
        }
        return lo > 0 ? lo - 1 : nil
    }

    // Reference lines outlive the signal. Only a later confirmed box replaces the four
    // axis levels; neither an invalidation nor the end of an M1-C changes their prices.
    static func lines(ranges: [StructureRange], left: Double, right: Double,
                      settings: StructureRangeSettings, palette: TerminalPalette,
                      cloudWidth: CGFloat?) -> [ChartLineItem] {
        guard left <= right, let current = lastReady(in: ranges, at: right) else { return [] }
        let first = settings.showHistory ? (lastReady(in: ranges, at: left) ?? 0) : current
        var result: [ChartLineItem] = []
        for i in first...current {
            let box = ranges[i]
            let latest = i == current
            var style = ChartRangeStyle(palette: palette, cloudWidth: cloudWidth, latest: latest)
            if !settings.followV3Style {
                style.boundary = Color(hex: settings.boundaryHex)
                style.boundaryWidth = CGFloat(min(3, max(0.5, settings.lineWidth)))
                style.extensionWidth = style.boundaryWidth
            }
            style.append(to: &result, id: "v4-" + box.id, high: box.high, low: box.low,
                         upperPrice: box.upper, lowerPrice: box.lower,
                         highTime: box.highTime, lowTime: box.lowTime, ready: box.readyTime,
                         end: latest ? nil : ranges[i + 1].readyTime, bounds: true,
                         extensions: settings.showExtensions, tags: latest && settings.showLabels)
        }
        return result
    }

    static func draw(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper, ranges: [StructureRange],
                     settings: StructureRangeSettings, cutoff: Double?, palette: TerminalPalette,
                     showInternal: Bool) -> [RayPriceTag] {
        let plot = mapper.plot
        let right = min(cutoff ?? .infinity, mapper.time(atX: plot.maxX))
        guard let current = lastReady(in: ranges, at: right) else { return [] }
        let left = mapper.time(atX: plot.minX)
        guard left <= right else { return [] }
        let first = settings.showHistory ? (lastReady(in: ranges, at: left) ?? 0) : current
        let tint = settings.followV3Style ? palette.v19ExtremaLine : Color(hex: settings.boundaryHex)
        var layer = ctx
        layer.clip(to: Path(plot))
        for i in first...current {
            let range = ranges[i]
            let active = i == current && range.isActive(at: right)
            let readyX = mapper.x(atTime: range.readyTime)
            func mark(_ price: Double, from time: Double, test: Double?) {
                let y = floor(mapper.y(forPrice: price)) + 0.5
                guard y >= plot.minY, y <= plot.maxY else { return }
                if let test {
                    let marker = CGRect(x: mapper.x(atTime: test) - 3, y: y - 3, width: 6, height: 6)
                    layer.stroke(Path(ellipseIn: marker), with: .color(tint.opacity(active ? 1 : 0.6)), lineWidth: 1.2)
                }
                guard active else { return }
                let origin = mapper.x(atTime: time)
                layer.fill(Path(ellipseIn: CGRect(x: origin - 2.3, y: y - 2.3, width: 4.6, height: 4.6)),
                           with: .color(tint))
                layer.fill(Path(CGRect(x: readyX - 0.75, y: y - 3.5, width: 1.5, height: 7)), with: .color(tint))
            }
            mark(range.high, from: range.highTime, test: range.highRetestTime)
            mark(range.low, from: range.lowTime, test: range.lowRetestTime)
        }

        let range = ranges[current]
        guard range.isActive(at: right), settings.showMidpoint || showInternal else { return [] }
        var tags: [RayPriceTag] = []
        let x = max(plot.minX, mapper.x(atTime: range.readyTime))
        func internalLine(_ price: Double, _ color: Color, _ label: String) {
            guard price > 0, x < plot.maxX else { return }
            let y = floor(mapper.y(forPrice: price)) + 0.5
            guard y >= plot.minY, y <= plot.maxY else { return }
            var path = Path()
            path.move(to: CGPoint(x: x, y: y))
            path.addLine(to: CGPoint(x: plot.maxX, y: y))
            layer.stroke(path, with: .color(color.opacity(0.95)), style: StrokeStyle(lineWidth: 0.9, dash: [4, 4]))
            guard settings.showLabels else { return }
            tags.append(RayPriceTag(price: price, y: y, color: color))
            if plot.maxX - x > 85 {
                let text = Text(label).font(.system(size: 10.5, weight: .medium)).foregroundStyle(color)
                layer.draw(text, at: CGPoint(x: plot.maxX - 7, y: y - 3), anchor: .bottomTrailing)
            }
        }
        if showInternal {
            let span = range.high - range.low
            for ratio in [0.618, 0.705] {
                internalLine(range.low + ratio * span, palette.innerFibUpper, "上 " + String(ratio))
                internalLine(range.high - ratio * span, palette.innerFibLower, "下 " + String(ratio))
            }
        }
        internalLine(range.midpoint, palette.midpointLine, "中线")
        return tags
    }
}

extension DesktopCandleCanvas {
    func drawStructureRanges(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper) -> [RayPriceTag] {
        guard showsStructureRange else { return [] }
        return StructureRangeOverlay.draw(ctx: &ctx, mapper: mapper, ranges: structureRanges,
                                          settings: indicatorSettings.structureRange,
                                          cutoff: replayCutoffTime, palette: palette,
                                          showInternal: config.wrappedValue.showInternalFib)
    }

    func structureMenu(at point: CGPoint, mapper: ChartCoordinateMapper) -> (String, () -> Void)? {
        guard showsStructureRange else { return nil }
        if structurePinned { return ("结构区间 · 恢复自动切换", { onPinStructure(nil) }) }
        let right = min(replayCutoffTime ?? .infinity, mapper.time(atX: mapper.plot.maxX))
        guard let current = StructureRangeOverlay.lastReady(in: structureRanges, at: right) else { return nil }
        let time = mapper.time(atX: point.x)
        let history = indicatorSettings.structureRange.showHistory
        // A wick can start before the range was confirmed. Prefer an explicit click on that ray.
        let byTime = StructureRangeOverlay.lastReady(in: structureRanges, at: min(time, right))
        let first = history ? (byTime ?? 0) : current
        let hit = (first...current).last { i in
            let box = structureRanges[i]
            guard time < (box.invalidatedAt ?? .infinity) else { return false }
            return (time >= box.highTime && abs(mapper.y(forPrice: box.high) - point.y) < 5)
                || (time >= box.lowTime && abs(mapper.y(forPrice: box.low) - point.y) < 5)
        }
        guard let index = hit ?? byTime, history || index == current else { return nil }
        let box = structureRanges[index]
        guard time < (box.invalidatedAt ?? .infinity), history || box.isActive(at: right) else { return nil }
        let limits = "\(PriceFormatter.format(box.low)) – \(PriceFormatter.format(box.high))"
        return ("固定结构区间 · \(limits)", { onPinStructure(box.id) })
    }
}

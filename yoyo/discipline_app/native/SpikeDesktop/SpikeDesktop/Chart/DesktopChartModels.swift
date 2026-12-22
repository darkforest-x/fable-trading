import Foundation
import SwiftUI

enum ChartLayoutMetricsDefaults {}

/// 1:1 TradingView Lightweight Charts physical-pixel candlestick geometry.
/// Aligns both body and wick strictly to Retina physical pixels (`1 / backingScale`) with exact parity symmetry
/// so bodies stay plump (~80% of slot width) and wicks stay crisp 1.0pt (2 physical pixels on Retina, matching TradingView).
enum CandleGeometryCalculator {
    static func dimensions(spacing: CGFloat, backingScale: CGFloat = 2.0) -> (bodyPx: CGFloat, wickPx: CGFloat) {
        let s = max(1.0, backingScale)
        let spacingPx = spacing * s
        let bodyPx: CGFloat
        if spacingPx <= 2.5 {
            bodyPx = max(1.0, floor(spacingPx))
        } else if spacingPx <= 5.5 {
            bodyPx = max(1.0, floor(spacingPx) - 1.0)
        } else {
            let raw = floor(spacingPx * 0.80)
            let gap = max(2.0, spacingPx - raw)
            bodyPx = max(2.0, floor(spacingPx - gap))
        }

        // 1:1 TradingView crisp 1.0pt wick (2 physical pixels on Retina 2x across all normal views;
        // falls back to 1 physical pixel only in ultra-dense overview where spacing < 3.5pt so wicks never crowd).
        let targetWickPx = max(1.0, round(s))
        let wickPx: CGFloat = spacingPx >= 7.0 ? targetWickPx : 1.0

        // Parity match in physical pixel space so wick sits dead-center inside body with zero half-pixel asymmetry
        var alignedBodyPx = bodyPx
        if alignedBodyPx >= 3.0 && (Int(alignedBodyPx) % 2) != (Int(wickPx) % 2) {
            if alignedBodyPx + 1.0 <= spacingPx - 1.0 {
                alignedBodyPx += 1.0
            } else {
                alignedBodyPx = max(1.0, alignedBodyPx - 1.0)
            }
        }
        return (alignedBodyPx, wickPx)
    }

    @inline(__always)
    static func snap(_ value: CGFloat, scale: CGFloat) -> CGFloat {
        round(value * scale) / scale
    }
}

enum ChartSubPaneKind: String, CaseIterable, Codable, Identifiable, Hashable {
    case spikeBurstV131
    case spikeBurstV9
    case spikeBurstV1
    case fanshenV1
    case stochastic
    case weightedFunding

    var id: String { rawValue }

    var defaultHeight: CGFloat {
        switch self {
        case .spikeBurstV131: return 146
        case .spikeBurstV9: return 138
        case .spikeBurstV1: return 132
        case .fanshenV1: return 142
        case .stochastic: return 124
        case .weightedFunding: return 138
        }
    }

    var shortTitle: String {
        switch self {
        case .spikeBurstV131: return "SPIKE V13.1"
        case .spikeBurstV9: return "SPIKE V9"
        case .spikeBurstV1: return "SPIKE BURST"
        case .fanshenV1: return "Stoch · 翻身V1"
        case .stochastic: return "Stoch"
        case .weightedFunding: return "持仓加权平均费率"
        }
    }

    var settingsTarget: IndicatorSettingsTarget? {
        switch self {
        case .spikeBurstV131: return .spikeBurstV131
        case .spikeBurstV9: return .spikeBurstV9
        case .spikeBurstV1: return .spikeBurstV1
        case .fanshenV1: return .fanshenV1
        case .stochastic: return .stochastic
        case .weightedFunding: return nil
        }
    }
}

struct ChartSubPaneLayout: Equatable, Identifiable {
    let kind: ChartSubPaneKind
    let dividerY: CGFloat
    let plotRect: CGRect
    let axisRect: CGRect

    var id: ChartSubPaneKind { kind }

    var dividerHitRect: CGRect {
        CGRect(x: plotRect.minX, y: dividerY - 4, width: plotRect.width + axisRect.width, height: 8)
    }

    var fullRect: CGRect {
        CGRect(x: plotRect.minX, y: plotRect.minY, width: plotRect.width + axisRect.width, height: plotRect.height)
    }
}

struct ChartLayoutMetrics: Equatable {
    static let rightAxisWidth: CGFloat = 72
    static let bottomAxisHeight: CGFloat = 26
    static let minSpacing: CGFloat = 1.0
    static let maxSpacing: CGFloat = 46.0
    static let defaultRightPadBars: CGFloat = 10.0
    static let minSubPaneHeight: CGFloat = 68.0
    static let maxSubPaneHeight: CGFloat = 360.0

    let totalSize: CGSize
    let plotRect: CGRect
    let priceAxisRect: CGRect
    let timeAxisRect: CGRect
    let subPanes: [ChartSubPaneLayout]

    /// Combined vertical plot span (main plot + all sub-panes) used for continuous vertical crosshair & time-axis hit testing.
    var allPlotsRect: CGRect {
        let bottom = subPanes.last?.plotRect.maxY ?? plotRect.maxY
        return CGRect(x: plotRect.minX, y: plotRect.minY, width: plotRect.width, height: max(0, bottom - plotRect.minY))
    }

    init(size: CGSize, subPaneSpecs: [(kind: ChartSubPaneKind, height: CGFloat)] = []) {
        totalSize = size
        let pw = max(60, size.width - Self.rightAxisWidth)
        let totalChartH = max(60, size.height - Self.bottomAxisHeight)

        if subPaneSpecs.isEmpty {
            plotRect = CGRect(x: 0, y: 0, width: pw, height: totalChartH)
            priceAxisRect = CGRect(x: pw, y: 0, width: Self.rightAxisWidth, height: totalChartH)
            timeAxisRect = CGRect(x: 0, y: totalChartH, width: pw, height: Self.bottomAxisHeight)
            subPanes = []
            return
        }

        // Preserve generous main candle plot height (at least 34% or 140pt when window permits)
        let minMainH = min(totalChartH * 0.55, max(120, totalChartH * 0.34))
        let maxSubBudget = max(0, totalChartH - minMainH)
        let rawHeights = subPaneSpecs.map { max(Self.minSubPaneHeight, min(Self.maxSubPaneHeight, $0.height)) }
        let rawTotalSub = rawHeights.reduce(0, +)
        let scale = rawTotalSub > maxSubBudget && rawTotalSub > 0 ? (maxSubBudget / rawTotalSub) : 1.0
        let finalHeights = rawHeights.map { max(48, floor($0 * scale)) }
        let totalSubH = finalHeights.reduce(0, +)
        let mainH = max(60, totalChartH - totalSubH)

        plotRect = CGRect(x: 0, y: 0, width: pw, height: mainH)
        priceAxisRect = CGRect(x: pw, y: 0, width: Self.rightAxisWidth, height: mainH)

        var built: [ChartSubPaneLayout] = []
        var cursorY = mainH
        for (idx, spec) in subPaneSpecs.enumerated() {
            let h = finalHeights[idx]
            let pRect = CGRect(x: 0, y: cursorY, width: pw, height: h)
            let aRect = CGRect(x: pw, y: cursorY, width: Self.rightAxisWidth, height: h)
            built.append(ChartSubPaneLayout(kind: spec.kind, dividerY: cursorY, plotRect: pRect, axisRect: aRect))
            cursorY += h
        }
        subPanes = built
        timeAxisRect = CGRect(x: 0, y: totalChartH, width: pw, height: Self.bottomAxisHeight)
    }

    func hitTestDivider(at point: CGPoint) -> ChartSubPaneKind? {
        for pane in subPanes {
            if pane.dividerHitRect.contains(point) {
                return pane.kind
            }
        }
        return nil
    }

    func subPane(containing point: CGPoint) -> ChartSubPaneLayout? {
        subPanes.first { $0.plotRect.contains(point) }
    }
}

enum ChartPanMath {
    /// Positive `deltaX` (dragging content to the right) reveals earlier history on the left,
    /// which requires moving the right edge earlier (`rightOffsetBars` decreases).
    static func clampOffset(_ value: CGFloat, spacing: CGFloat, barCount: Int, plotWidth: CGFloat) -> CGFloat {
        let visibleBars = max(1, plotWidth / max(1, spacing))
        let lower = -max(0, CGFloat(barCount) - visibleBars * 0.18)
        let upper = visibleBars * 0.78
        return min(max(value, lower), upper)
    }

    static func bounds(spacing: CGFloat, barCount: Int, plotWidth: CGFloat) -> (lower: CGFloat, upper: CGFloat) {
        let visibleBars = max(1, plotWidth / max(1, spacing))
        let lower = -max(0, CGFloat(barCount) - visibleBars * 0.18)
        let upper = visibleBars * 0.78
        return (lower, upper)
    }

    static func pannedOffset(current: CGFloat, deltaX: CGFloat, spacing: CGFloat, barCount: Int, plotWidth: CGFloat) -> CGFloat {
        let next = current - deltaX / max(1, spacing)
        return clampOffset(next, spacing: spacing, barCount: barCount, plotWidth: plotWidth)
    }
}

/// Decides when the chart viewport is close enough to (or past) the oldest loaded candle
/// to trigger on-demand historical candle pagination.
enum ChartHistoryTrigger {
    static func shouldLoadMore(
        bars: [Candle],
        period: CandlePeriod,
        spacing: CGFloat,
        rightOffsetBars: CGFloat,
        plotWidth: CGFloat,
        leadBars: CGFloat = 60
    ) -> Bool {
        guard let first = bars.first?.time, let last = bars.last?.time,
              period.seconds > 0, spacing > 0, plotWidth > 20 else {
            return false
        }
        let totalSpanBars = CGFloat((last - first) / period.seconds)
        let visibleBars = plotWidth / spacing
        let leftVisiblePos = (totalSpanBars + rightOffsetBars) - visibleBars
        return leftVisiblePos <= leadBars
    }
}

/// Exact Liang-Barsky parametric segment clipper so oblique trendlines preserve exact slope
/// even when anchors scroll thousands of pixels outside the visible viewport.
enum ChartLineClipper {
    static func clipSegment(_ p1: CGPoint, _ p2: CGPoint, to rect: CGRect) -> (CGPoint, CGPoint)? {
        guard p1.x.isFinite, p1.y.isFinite, p2.x.isFinite, p2.y.isFinite else { return nil }
        let dx = p2.x - p1.x
        let dy = p2.y - p1.y
        var t0: CGFloat = 0
        var t1: CGFloat = 1

        func clip(_ p: CGFloat, _ q: CGFloat) -> Bool {
            if abs(p) < 1e-12 {
                return q >= 0
            }
            let r = q / p
            if p < 0 {
                if r > t1 { return false }
                if r > t0 { t0 = r }
            } else {
                if r < t0 { return false }
                if r < t1 { t1 = r }
            }
            return true
        }

        guard clip(-dx, p1.x - rect.minX),
              clip(dx, rect.maxX - p1.x),
              clip(-dy, p1.y - rect.minY),
              clip(dy, rect.maxY - p1.y) else {
            return nil
        }

        let c1 = CGPoint(x: p1.x + t0 * dx, y: p1.y + t0 * dy)
        let c2 = CGPoint(x: p1.x + t1 * dx, y: p1.y + t1 * dy)
        return (c1, c2)
    }

    /// Extends ray starting at `origin` passing through `through` to the right/bounding edge of `rect`.
    static func clipRay(origin: CGPoint, through: CGPoint, to rect: CGRect) -> (CGPoint, CGPoint)? {
        let dx = through.x - origin.x
        let dy = through.y - origin.y
        let len = hypot(dx, dy)
        guard len > 1e-6 else { return nil }
        let reach = max(rect.width, rect.height) * 8 + max(abs(origin.x - rect.midX), abs(origin.y - rect.midY)) * 2
        let scale = reach / len
        let far = CGPoint(x: origin.x + dx * scale, y: origin.y + dy * scale)
        return clipSegment(origin, far, to: rect)
    }
}

struct ChartGlide {
    /// Smooth macOS-grade inertial deceleration + target cubic ease-out for butter-smooth horizontal navigation.
    enum Kind {
        case inertia(velocityBarsPerSec: Double, decay: Double)
        case easeTo(targetOffset: CGFloat)
    }

    static let decay: Double = 5.4
    let start: Date
    let originOffset: CGFloat
    let kind: Kind
    let lower: CGFloat
    let upper: CGFloat
    let duration: Double

    init?(originOffset: CGFloat, pixelSpeedX: CGFloat, spacing: CGFloat, lower: CGFloat, upper: CGFloat) {
        guard spacing > 0, pixelSpeedX.isFinite, abs(pixelSpeedX) > 220 else { return nil }
        // Positive pixelSpeedX (fling right) decreases rightOffsetBars.
        let dampedSpeed = pixelSpeedX * 0.72
        let v = Double(-dampedSpeed / spacing)
        let edge = Double((v > 0 ? upper : lower) - originOffset)
        guard edge * v > 0 else { return nil }
        let toRest = log(Double(abs(dampedSpeed)) / 18.0) / Self.decay
        let reach = edge * Self.decay / v
        let toEdge = reach < 1.0 ? -log(1.0 - reach) / Self.decay : .infinity
        self.start = Date()
        self.originOffset = originOffset
        self.kind = .inertia(velocityBarsPerSec: v, decay: Self.decay)
        self.lower = lower
        self.upper = upper
        self.duration = max(0.06, min(0.62, min(toRest, toEdge)))
    }

    static func easeTo(
        from originOffset: CGFloat,
        to targetOffset: CGFloat,
        duration: Double = 0.28,
        lower: CGFloat = -1_000_000,
        upper: CGFloat = 1_000_000
    ) -> ChartGlide? {
        guard abs(targetOffset - originOffset) > 0.05 else { return nil }
        return ChartGlide(
            start: Date(),
            originOffset: originOffset,
            kind: .easeTo(targetOffset: targetOffset),
            lower: lower,
            upper: upper,
            duration: max(0.08, duration)
        )
    }

    private init(start: Date, originOffset: CGFloat, kind: Kind, lower: CGFloat, upper: CGFloat, duration: Double) {
        self.start = start
        self.originOffset = originOffset
        self.kind = kind
        self.lower = lower
        self.upper = upper
        self.duration = duration
    }

    func offset(at date: Date) -> CGFloat {
        let t = min(max(0, date.timeIntervalSince(start)), duration)
        let val: CGFloat
        switch kind {
        case let .inertia(v, decay):
            val = originOffset + CGFloat(v / decay * (1.0 - exp(-decay * t)))
        case let .easeTo(target):
            let p = t / max(1e-6, duration)
            // Quintic ease-out for silky-smooth deceleration
            let ease = 1.0 - pow(1.0 - p, 4.0)
            val = originOffset + (target - originOffset) * CGFloat(ease)
        }
        return min(max(val, lower), upper)
    }

    func isFinished(at date: Date) -> Bool {
        date.timeIntervalSince(start) >= duration
    }
}

struct ChartPriceDomain: Equatable {
    var low: Double
    var high: Double

    var span: Double { max(1e-12, high - low) }

    func scaled(by factor: Double, isLog: Bool) -> ChartPriceDomain {
        let f = min(10.0, max(0.08, factor))
        if isLog && low > 0 && high > low {
            let lLo = log(low), lHi = log(high)
            let mid = (lLo + lHi) * 0.5
            let half = max(1e-5, (lHi - lLo) * 0.5 * f)
            return ChartPriceDomain(low: max(1e-12, exp(mid - half)), high: exp(mid + half))
        }
        let mid = (low + high) * 0.5
        let half = max(1e-9, (high - low) * 0.5 * f)
        return ChartPriceDomain(low: mid - half, high: mid + half)
    }

    /// Shifts vertical domain when user drags canvas by `deltaY` screen pixels (down = positive `deltaY`).
    func shifted(deltaY: CGFloat, plotHeight: CGFloat, isLog: Bool) -> ChartPriceDomain {
        guard plotHeight > 1 else { return self }
        let frac = Double(deltaY / plotHeight)
        if isLog && low > 0 && high > low {
            let lLo = log(low), lHi = log(high)
            let delta = frac * (lHi - lLo)
            return ChartPriceDomain(low: max(1e-12, exp(lLo + delta)), high: exp(lHi + delta))
        }
        let delta = frac * (high - low)
        return ChartPriceDomain(low: low + delta, high: high + delta)
    }
}

struct ChartCoordinateMapper {
    let bars: [Candle]
    let periodSeconds: Double
    let plot: CGRect
    let spacing: CGFloat
    /// Bar coordinate at the right edge of `plot`.
    let rightBarPos: CGFloat
    let priceLow: Double
    let priceHigh: Double
    let isLogScale: Bool

    init(
        bars: [Candle],
        periodSeconds: Double,
        plot: CGRect,
        spacing: CGFloat,
        rightBarPos: CGFloat,
        priceLow: Double,
        priceHigh: Double,
        isLogScale: Bool = false
    ) {
        self.bars = bars
        self.periodSeconds = periodSeconds
        self.plot = plot
        self.spacing = spacing
        self.rightBarPos = rightBarPos
        self.priceLow = priceLow
        self.priceHigh = priceHigh
        self.isLogScale = isLogScale && priceLow > 0 && priceHigh > priceLow
    }

    var firstTime: Double { bars.first?.time ?? 0 }
    var spanPrice: Double { max(1e-12, priceHigh - priceLow) }
    private var logLow: Double { log(max(priceLow, 1e-12)) }
    private var logSpan: Double { max(1e-9, log(max(priceHigh, 1e-12)) - logLow) }

    func x(forBarPos pos: CGFloat) -> CGFloat {
        plot.maxX - (rightBarPos - pos) * spacing
    }

    func barPos(forX x: CGFloat) -> CGFloat {
        rightBarPos - (plot.maxX - x) / max(0.1, spacing)
    }

    func barPos(atTime time: Double) -> CGFloat {
        guard periodSeconds > 0, !bars.isEmpty else { return 0 }
        return CGFloat((time - firstTime) / periodSeconds)
    }

    func time(atBarPos pos: CGFloat) -> Double {
        guard !bars.isEmpty else { return 0 }
        return firstTime + Double(pos) * periodSeconds
    }

    func x(atTime time: Double) -> CGFloat {
        x(forBarPos: barPos(atTime: time))
    }

    func time(atX x: CGFloat) -> Double {
        time(atBarPos: barPos(forX: x))
    }

    func y(forPrice price: Double) -> CGFloat {
        if isLogScale {
            let safe = max(price, 1e-12)
            let ratio = (log(safe) - logLow) / logSpan
            return plot.maxY - CGFloat(ratio) * plot.height
        }
        let ratio = (price - priceLow) / spanPrice
        return plot.maxY - CGFloat(ratio) * plot.height
    }

    func price(forY y: CGFloat) -> Double {
        let ratio = Double((plot.maxY - y) / max(1, plot.height))
        if isLogScale {
            return exp(logLow + ratio * logSpan)
        }
        return priceLow + ratio * spanPrice
    }

    func nearestCandleIndex(atTime targetTime: Double) -> Int? {
        guard !bars.isEmpty else { return nil }
        var lo = 0, hi = bars.count - 1
        while lo < hi {
            let mid = (lo + hi) >> 1
            if bars[mid].time < targetTime { lo = mid + 1 } else { hi = mid }
        }
        if lo > 0 && abs(bars[lo - 1].time - targetTime) < abs(bars[lo].time - targetTime) {
            return lo - 1
        }
        return lo
    }

    func visibleIndexRange() -> ClosedRange<Int>? {
        guard !bars.isEmpty else { return nil }
        let leftTime = time(atX: plot.minX) - periodSeconds
        let rightTime = time(atX: plot.maxX) + periodSeconds
        guard let first = nearestCandleIndex(atTime: leftTime),
              let last = nearestCandleIndex(atTime: rightTime) else { return nil }
        let lo = max(0, min(first, last))
        let hi = min(bars.count - 1, max(first, last))
        return lo <= hi ? lo...hi : nil
    }
}

enum ChartScaleCalculator {
    static func autoDomain(
        bars: [Candle],
        visibleRange: ClosedRange<Int>?,
        extraPrices: [Double],
        isLogScale: Bool = false
    ) -> ChartPriceDomain {
        var lo = Double.infinity
        var hi = -Double.infinity
        if let range = visibleRange, range.lowerBound >= 0, range.upperBound < bars.count {
            for b in bars[range] {
                lo = min(lo, b.low)
                hi = max(hi, b.high)
            }
        }
        for p in extraPrices where p.isFinite && p > 0 {
            lo = min(lo, p)
            hi = max(hi, p)
        }
        if !lo.isFinite || !hi.isFinite {
            lo = 0.9; hi = 1.1
        }
        if hi - lo < max(abs(hi) * 1e-6, 1e-9) {
            let pad = max(abs(hi) * 0.005, 1e-6)
            lo -= pad
            hi += pad
        }
        if isLogScale && lo > 0 && hi > lo {
            let lLo = log(lo), lHi = log(hi)
            let lSpan = max(1e-4, lHi - lLo)
            return ChartPriceDomain(low: max(1e-12, exp(lLo - lSpan * 0.14)), high: exp(lHi + lSpan * 0.08))
        }
        let span = hi - lo
        return ChartPriceDomain(low: lo - span * 0.14, high: hi + span * 0.08)
    }

    static func priceDomain(
        bars: [Candle],
        visibleRange: ClosedRange<Int>?,
        extraPrices: [Double],
        autoScale: Bool,
        manualDomain: ChartPriceDomain? = nil,
        isLogScale: Bool = false,
        yZoom: Double = 1.0,
        yShift: Double = 0.0
    ) -> (low: Double, high: Double) {
        if !autoScale, let manual = manualDomain, manual.high > manual.low {
            if isLogScale && manual.low <= 0 {
                return (max(1e-12, manual.high * 0.01), manual.high)
            }
            return (manual.low, manual.high)
        }
        let base = autoDomain(bars: bars, visibleRange: visibleRange, extraPrices: extraPrices, isLogScale: isLogScale)
        if autoScale {
            return (base.low, base.high)
        }
        let zoom = (yZoom.isFinite && yZoom > 0) ? yZoom : 1.0
        let shift = yShift.isFinite ? yShift : 0.0
        let baseSpan = base.high - base.low
        let half = baseSpan * 0.5 * zoom
        let center = (base.low + base.high) * 0.5 + shift * baseSpan
        return (center - half, center + half)
    }

    static func niceTicks(low: Double, high: Double, targetCount: Int = 8, isLogScale: Bool = false) -> [Double] {
        guard low.isFinite, high.isFinite, high > low, targetCount >= 2 else { return [] }
        if isLogScale && low > 0 {
            let lLo = log10(low), lHi = log10(high)
            let decades = lHi - lLo
            if decades > 0.35 {
                let multipliers: [Double] = decades > 1.2 ? [1, 2, 5] : [1, 1.5, 2, 3, 4, 5, 7, 8.5]
                let minExp = Int(floor(lLo))
                let maxExp = Int(ceil(lHi))
                var out: [Double] = []
                for e in minExp...maxExp {
                    let base = pow(10.0, Double(e))
                    for m in multipliers {
                        let v = m * base
                        if v >= low && v <= high { out.append(v) }
                    }
                }
                if out.count >= 3 { return out }
            }
        }
        let range = high - low
        let rough = range / Double(targetCount)
        let mag = pow(10.0, floor(log10(rough)))
        let norm = rough / mag
        let stepNorm: Double
        if norm < 1.5 { stepNorm = 1 }
        else if norm < 3.0 { stepNorm = 2 }
        else if norm < 7.0 { stepNorm = 5 }
        else { stepNorm = 10 }
        let step = stepNorm * mag
        guard step > 0, step.isFinite else { return [] }
        let start = ceil(low / step) * step
        var out: [Double] = []
        var val = start
        var safety = 0
        while val <= high && safety < 32 {
            out.append(val)
            val += step
            safety += 1
        }
        return out
    }
}

struct MagnetSnapResult: Equatable {
    let point: DrawingPoint
    let didSnap: Bool
    let screenPoint: CGPoint?
    let kindLabel: String?
}

enum ChartMagnet {
    static func snapPoint(
        cursor: CGPoint,
        mapper: ChartCoordinateMapper,
        enabled: Bool,
        threshold: CGFloat = 22
    ) -> DrawingPoint {
        snapWithInfo(cursor: cursor, mapper: mapper, enabled: enabled, threshold: threshold).point
    }

    static func snapWithInfo(
        cursor: CGPoint,
        mapper: ChartCoordinateMapper,
        enabled: Bool,
        threshold: CGFloat = 24
    ) -> MagnetSnapResult {
        let rawTime = mapper.time(atX: cursor.x)
        let rawPrice = mapper.price(forY: cursor.y)
        let fallback = DrawingPoint(time: rawTime, price: max(1e-9, rawPrice))
        guard enabled, let idx = mapper.nearestCandleIndex(atTime: rawTime) else {
            return MagnetSnapResult(point: fallback, didSnap: false, screenPoint: nil, kindLabel: nil)
        }
        let bar = mapper.bars[idx]
        let barX = mapper.x(atTime: bar.time)
        guard abs(barX - cursor.x) <= threshold else {
            return MagnetSnapResult(point: fallback, didSnap: false, screenPoint: nil, kindLabel: nil)
        }
        let candidates: [(Double, String)] = [
            (bar.high, "高"), (bar.low, "低"), (bar.open, "开"), (bar.close, "收")
        ]
        var bestPrice = rawPrice
        var bestLabel: String? = nil
        var bestDist = threshold
        for (price, label) in candidates {
            let dy = abs(mapper.y(forPrice: price) - cursor.y)
            if dy < bestDist {
                bestDist = dy
                bestPrice = price
                bestLabel = label
            }
        }
        if let bestLabel {
            let sp = CGPoint(x: barX, y: mapper.y(forPrice: bestPrice))
            return MagnetSnapResult(
                point: DrawingPoint(time: bar.time, price: max(1e-9, bestPrice)),
                didSnap: true,
                screenPoint: sp,
                kindLabel: bestLabel
            )
        }
        return MagnetSnapResult(point: fallback, didSnap: false, screenPoint: nil, kindLabel: nil)
    }

    /// Constrains cursor angle relative to origin to 0° / 45° / 90° when Shift is held.
    static func shiftConstrain(from origin: CGPoint, to cursor: CGPoint) -> CGPoint {
        let dx = cursor.x - origin.x
        let dy = cursor.y - origin.y
        let angle = atan2(dy, dx)
        let snapped = round(angle / (.pi / 4)) * (.pi / 4)
        let dist = hypot(dx, dy)
        return CGPoint(x: origin.x + cos(snapped) * dist, y: origin.y + sin(snapped) * dist)
    }
}

/// Interactive hit-testing for user drawings: prioritizes anchor handles over segment bodies.
enum DrawingHitTest {
    enum HitPart: Equatable {
        case handle(Int)
        case body
    }

    struct HitResult: Equatable {
        let drawingId: String
        let part: HitPart
    }

    static func hitTest(
        point: CGPoint,
        drawings: [ChartDrawingItem],
        mapper: ChartCoordinateMapper,
        handleRadius: CGFloat = 9.0,
        bodyTolerance: CGFloat = 6.5
    ) -> HitResult? {
        let plot = mapper.plot
        // Top-most (newest) drawing wins
        for item in drawings.reversed() {
            let pts = item.points.map { CGPoint(x: mapper.x(atTime: $0.time), y: mapper.y(forPrice: $0.price)) }
            guard let p0 = pts.first else { continue }

            // 1. Check handles first
            if item.type == .long || item.type == .short, pts.count >= 3 {
                let leftX = min(p0.x, pts[1].x)
                let rightX = max(max(p0.x, pts[1].x), leftX + 36)
                let midX = (leftX + rightX) * 0.5
                let positionHandles: [CGPoint] = [
                    CGPoint(x: leftX, y: p0.y),     // 0: entry left
                    CGPoint(x: midX, y: pts[1].y),  // 1: TP edge midpoint
                    CGPoint(x: midX, y: pts[2].y),  // 2: SL edge midpoint
                    CGPoint(x: rightX, y: p0.y),    // 3: right width edge
                ]
                for (i, hp) in positionHandles.enumerated() {
                    if hypot(point.x - hp.x, point.y - hp.y) <= handleRadius {
                        return HitResult(drawingId: item.id, part: .handle(i))
                    }
                }
            } else {
                for (i, hp) in pts.enumerated() {
                    if hypot(point.x - hp.x, point.y - hp.y) <= handleRadius {
                        return HitResult(drawingId: item.id, part: .handle(i))
                    }
                }
            }

            // 2. Check body geometry
            switch item.type {
            case .hline:
                if abs(point.y - p0.y) <= bodyTolerance && plot.contains(point) {
                    return HitResult(drawingId: item.id, part: .body)
                }
            case .vline:
                if abs(point.x - p0.x) <= bodyTolerance && plot.contains(point) {
                    return HitResult(drawingId: item.id, part: .body)
                }
            case .hray:
                if abs(point.y - p0.y) <= bodyTolerance && point.x >= p0.x - bodyTolerance && point.x <= plot.maxX {
                    return HitResult(drawingId: item.id, part: .body)
                }
            case .trend, .ray:
                guard pts.count >= 2 else { continue }
                if item.type == .ray || item.extendRight == true {
                    if let (c1, c2) = ChartLineClipper.clipRay(origin: p0, through: pts[1], to: plot),
                       distanceToSegment(point, c1, c2) <= bodyTolerance {
                        return HitResult(drawingId: item.id, part: .body)
                    }
                } else if distanceToSegment(point, p0, pts[1]) <= bodyTolerance {
                    return HitResult(drawingId: item.id, part: .body)
                }
            case .rect:
                guard pts.count >= 2 else { continue }
                let rect = CGRect(x: min(p0.x, pts[1].x), y: min(p0.y, pts[1].y), width: abs(pts[1].x - p0.x), height: abs(pts[1].y - p0.y))
                if rect.insetBy(dx: -5, dy: -5).contains(point) {
                    return HitResult(drawingId: item.id, part: .body)
                }
            case .text:
                let labelW = max(54, CGFloat((item.text ?? "标注").count) * 9.0 + 16)
                let rect = CGRect(x: p0.x - 6, y: p0.y - 14, width: labelW, height: 26)
                if rect.contains(point) {
                    return HitResult(drawingId: item.id, part: .body)
                }
            case .channel:
                guard pts.count >= 2 else { continue }
                if distanceToSegment(point, p0, pts[1]) <= bodyTolerance {
                    return HitResult(drawingId: item.id, part: .body)
                }
                if pts.count >= 3 {
                    let dy = pts[2].y - p0.y
                    let q0 = CGPoint(x: p0.x, y: p0.y + dy)
                    let q1 = CGPoint(x: pts[1].x, y: pts[1].y + dy)
                    if distanceToSegment(point, q0, q1) <= bodyTolerance {
                        return HitResult(drawingId: item.id, part: .body)
                    }
                }
            case .fib:
                guard pts.count >= 2 else { continue }
                let fs = item.fibSettings ?? FibRetracementSettings.load()
                let rawLeft = min(p0.x, pts[1].x)
                let rawRight = max(max(p0.x, pts[1].x), rawLeft + 60)
                let left: CGFloat = (fs.extendMode == .left || fs.extendMode == .both) ? plot.minX : rawLeft
                let right: CGFloat = (fs.extendMode == .right || fs.extendMode == .both) ? plot.maxX : max(rawRight, plot.minX)
                if point.x >= left - bodyTolerance && point.x <= right + bodyTolerance + 90 {
                    let aPrice = item.points[0].price, bPrice = item.points[1].price
                    let span = aPrice - bPrice
                    for lv in fs.levels where lv.enabled {
                        let y = mapper.y(forPrice: bPrice + span * lv.ratio)
                        if abs(point.y - y) <= bodyTolerance {
                            return HitResult(drawingId: item.id, part: .body)
                        }
                    }
                }
            case .long, .short:
                guard pts.count >= 2 else { continue }
                let left = min(p0.x, pts[1].x)
                let width = max(24, abs(pts[1].x - p0.x))
                let tpRect = CGRect(x: left, y: min(p0.y, pts[1].y), width: width, height: abs(pts[1].y - p0.y))
                if tpRect.insetBy(dx: -4, dy: -4).contains(point) {
                    return HitResult(drawingId: item.id, part: .body)
                }
                if pts.count >= 3 {
                    let slRect = CGRect(x: left, y: min(p0.y, pts[2].y), width: width, height: abs(pts[2].y - p0.y))
                    if slRect.insetBy(dx: -4, dy: -4).contains(point) {
                        return HitResult(drawingId: item.id, part: .body)
                    }
                }
            case .measure:
                guard pts.count >= 2 else { continue }
                let rect = CGRect(x: min(p0.x, pts[1].x), y: min(p0.y, pts[1].y), width: abs(pts[1].x - p0.x), height: abs(pts[1].y - p0.y))
                if rect.insetBy(dx: -4, dy: -4).contains(point) {
                    return HitResult(drawingId: item.id, part: .body)
                }
            case .select, .zoomIn:
                break
            }
        }
        return nil
    }

    static func hitTestPriceAlert(
        point: CGPoint,
        alerts: [PriceAlertItem],
        mapper: ChartCoordinateMapper,
        tolerance: CGFloat = 7.0
    ) -> PriceAlertItem? {
        guard mapper.plot.contains(point) else { return nil }
        for alert in alerts where alert.isActive {
            let y = mapper.y(forPrice: alert.targetPrice)
            if abs(point.y - y) <= tolerance {
                return alert
            }
        }
        return nil
    }

    static func distanceToSegment(_ p: CGPoint, _ a: CGPoint, _ b: CGPoint) -> CGFloat {
        let vx = b.x - a.x, vy = b.y - a.y
        let len2 = vx * vx + vy * vy
        if len2 < 1e-6 { return hypot(p.x - a.x, p.y - a.y) }
        let t = max(0, min(1, ((p.x - a.x) * vx + (p.y - a.y) * vy) / len2))
        let proj = CGPoint(x: a.x + t * vx, y: a.y + t * vy)
        return hypot(p.x - proj.x, p.y - proj.y)
    }
}

enum ChartTimePreset: String, CaseIterable, Identifiable {
    case d1 = "1天"
    case d5 = "5天"
    case m1 = "1个月"
    case m3 = "3个月"
    case y1 = "1年"
    case all = "全部"

    var id: String { rawValue }

    var seconds: Double? {
        switch self {
        case .d1: return 86_400
        case .d5: return 5 * 86_400
        case .m1: return 30 * 86_400
        case .m3: return 90 * 86_400
        case .y1: return 365 * 86_400
        case .all: return nil
        }
    }
}

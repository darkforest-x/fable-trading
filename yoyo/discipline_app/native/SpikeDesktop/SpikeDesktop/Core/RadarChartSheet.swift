import CoreGraphics
import CoreText
import Foundation
import ImageIO
import UniformTypeIdentifiers

/// Renders the four closed MarketRadar frames as an anonymous, price-axis-free PNG.
enum RadarChartSheet {
    static let imageWidth = 1_360
    static let imageHeight = 880

    enum RenderError: Error {
        case invalidFrameCount
        case insufficientCandles(CandlePeriod)
        case invalidCandle(CandlePeriod, Int)
        case unconfirmedCandle(CandlePeriod, Int)
        case nonContinuousFrame(CandlePeriod, Int)
        case unableToCreateBitmap
        case unableToEncodePNG
    }

    private static let visibleCandleCount = 80
    private static let outerMargin: CGFloat = 24
    private static let panelGap: CGFloat = 16

    private enum Palette {
        static let background = CGColor(red: 0.035, green: 0.055, blue: 0.082, alpha: 1)
        static let panel = CGColor(red: 0.060, green: 0.086, blue: 0.122, alpha: 1)
        static let border = CGColor(red: 0.14, green: 0.19, blue: 0.25, alpha: 1)
        static let grid = CGColor(red: 0.18, green: 0.24, blue: 0.31, alpha: 0.52)
        static let text = CGColor(red: 0.90, green: 0.93, blue: 0.97, alpha: 1)
        static let muted = CGColor(red: 0.56, green: 0.63, blue: 0.71, alpha: 1)
        static let bullish = CGColor(red: 0.12, green: 0.78, blue: 0.56, alpha: 1)
        static let bearish = CGColor(red: 0.94, green: 0.30, blue: 0.36, alpha: 1)
        static let bullishCloud = CGColor(red: 0.10, green: 0.78, blue: 0.55, alpha: 0.20)
        static let bearishCloud = CGColor(red: 0.92, green: 0.27, blue: 0.34, alpha: 0.20)
        static let ema20 = CGColor(red: 0.52, green: 0.83, blue: 0.98, alpha: 1)
        static let ema50 = CGColor(red: 0.91, green: 0.75, blue: 0.47, alpha: 1)
        static let volumeBullish = CGColor(red: 0.12, green: 0.78, blue: 0.56, alpha: 0.72)
        static let volumeBearish = CGColor(red: 0.94, green: 0.30, blue: 0.36, alpha: 0.72)
        static let volumeBaseline = CGColor(red: 0.23, green: 0.29, blue: 0.36, alpha: 1)
    }

    /// Encodes a 2×2 PNG. Frames must be in `MarketRadar.periods` order and contain
    /// complete, confirmed, continuous candles; timestamps and absolute prices are never drawn.
    static func render(_ frames: [[Candle]]) throws -> Data {
        guard frames.count == MarketRadar.periods.count else {
            throw RenderError.invalidFrameCount
        }
        for (frameIndex, frame) in frames.enumerated() {
            let period = MarketRadar.periods[frameIndex]
            guard frame.count >= 50 else { throw RenderError.insufficientCandles(period) }
            try validate(frame, period: period)
        }

        guard let context = CGContext(
            data: nil,
            width: imageWidth,
            height: imageHeight,
            bitsPerComponent: 8,
            bytesPerRow: imageWidth * 4,
            space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue
        ) else {
            throw RenderError.unableToCreateBitmap
        }

        context.setAllowsAntialiasing(true)
        context.setShouldAntialias(true)
        context.interpolationQuality = .high
        context.setFillColor(Palette.background)
        context.fill(CGRect(x: 0, y: 0, width: imageWidth, height: imageHeight))

        let panelWidth = (CGFloat(imageWidth) - outerMargin * 2 - panelGap) / 2
        let panelHeight = (CGFloat(imageHeight) - outerMargin * 2 - panelGap) / 2
        for index in frames.indices {
            let column = index % 2
            let rowFromTop = index / 2
            let x = outerMargin + CGFloat(column) * (panelWidth + panelGap)
            let y = outerMargin + CGFloat(1 - rowFromTop) * (panelHeight + panelGap)
            let panel = CGRect(x: x, y: y, width: panelWidth, height: panelHeight)
            try drawPanel(frames[index], period: MarketRadar.periods[index], in: panel, context: context)
        }

        guard let image = context.makeImage() else { throw RenderError.unableToCreateBitmap }
        let output = NSMutableData()
        guard let destination = CGImageDestinationCreateWithData(
            output as CFMutableData,
            UTType.png.identifier as CFString,
            1,
            nil
        ) else {
            throw RenderError.unableToEncodePNG
        }
        CGImageDestinationAddImage(destination, image, nil)
        guard CGImageDestinationFinalize(destination) else { throw RenderError.unableToEncodePNG }
        return output as Data
    }

    private static func validate(_ frame: [Candle], period: CandlePeriod) throws {
        let step = period.seconds
        for index in frame.indices {
            let candle = frame[index]
            guard candle.isValid else { throw RenderError.invalidCandle(period, index) }
            guard candle.confirmed else { throw RenderError.unconfirmedCandle(period, index) }

            let alignedTime = (candle.time / step).rounded() * step
            guard alignedTime.isFinite, abs(candle.time - alignedTime) <= 1e-3 else {
                throw RenderError.nonContinuousFrame(period, index)
            }
            if index > 0 {
                let interval = candle.time - frame[index - 1].time
                guard abs(interval - step) <= 1e-3 else {
                    throw RenderError.nonContinuousFrame(period, index)
                }
            }
        }
    }

    private static func drawPanel(
        _ frame: [Candle],
        period: CandlePeriod,
        in panel: CGRect,
        context: CGContext
    ) throws {
        let panelPath = CGPath(roundedRect: panel, cornerWidth: 10, cornerHeight: 10, transform: nil)
        context.addPath(panelPath)
        context.setFillColor(Palette.panel)
        context.fillPath()
        context.addPath(panelPath)
        context.setStrokeColor(Palette.border)
        context.setLineWidth(1)
        context.strokePath()

        let visibleStart = max(0, frame.count - visibleCandleCount)
        let visible = Array(frame[visibleStart...])
        let fastEMA = ComputedIndicators.computeEMA(candles: frame, period: 20, step: period.seconds)
        let slowEMA = ComputedIndicators.computeEMA(candles: frame, period: 50, step: period.seconds)
        let fast = Array(fastEMA[visibleStart...])
        let slow = Array(slowEMA[visibleStart...])
        guard fast.count == visible.count, slow.count == visible.count,
              fast.allSatisfy({ $0?.isFinite == true }), slow.allSatisfy({ $0?.isFinite == true }) else {
            throw RenderError.invalidCandle(period, frame.count - 1)
        }

        drawHeader(period: period, visibleCount: visible.count, panel: panel, context: context)

        let plot = CGRect(
            x: panel.minX + 18,
            y: panel.minY + 98,
            width: panel.width - 36,
            height: panel.height - 152
        )
        let volume = CGRect(x: plot.minX, y: panel.minY + 34, width: plot.width, height: 50)
        drawGrid(in: plot, context: context)

        let minPrice = visible.map(\.low).min() ?? 0
        let maxPrice = visible.map(\.high).max() ?? 0
        let priceSpan = maxPrice - minPrice
        let count = visible.count
        let slotWidth = plot.width / CGFloat(count)
        func xPosition(_ index: Int) -> CGFloat {
            plot.minX + (CGFloat(index) + 0.5) * slotWidth
        }
        func yPosition(_ value: Double) -> CGFloat {
            let unit: Double = priceSpan > 0 ? (value - minPrice) / priceSpan : 0.5
            return plot.minY + plot.height * CGFloat(0.04 + 0.92 * min(1, max(0, unit)))
        }

        context.saveGState()
        context.clip(to: plot)
        drawCloud(fast: fast, slow: slow, xPosition: xPosition, yPosition: yPosition, context: context)
        drawCandles(visible, xPosition: xPosition, yPosition: yPosition, slotWidth: slotWidth, context: context)
        drawEMALines(fast: fast, slow: slow, xPosition: xPosition, yPosition: yPosition, context: context)
        context.restoreGState()

        drawVolumes(visible, in: volume, slotWidth: slotWidth, context: context)
        drawBarIndexLabels(count: count, xPosition: xPosition, panel: panel, context: context)
    }

    private static func drawHeader(period: CandlePeriod, visibleCount: Int, panel: CGRect, context: CGContext) {
        let baseline = panel.maxY - 31
        drawText(period.label, at: CGPoint(x: panel.minX + 17, y: baseline), font: boldFont(16), color: Palette.text, context: context)

        let legendY = baseline + 1
        context.setStrokeColor(Palette.ema20)
        context.setLineWidth(2)
        context.move(to: CGPoint(x: panel.minX + 88, y: legendY + 4))
        context.addLine(to: CGPoint(x: panel.minX + 101, y: legendY + 4))
        context.strokePath()
        drawText("EMA20", at: CGPoint(x: panel.minX + 106, y: legendY), font: regularFont(9), color: Palette.muted, context: context)

        context.setStrokeColor(Palette.ema50)
        context.setLineWidth(2)
        context.move(to: CGPoint(x: panel.minX + 158, y: legendY + 4))
        context.addLine(to: CGPoint(x: panel.minX + 171, y: legendY + 4))
        context.strokePath()
        drawText("EMA50", at: CGPoint(x: panel.minX + 176, y: legendY), font: regularFont(9), color: Palette.muted, context: context)

        let rangeText = String(format: "K01-K%02d", visibleCount)
        drawText(rangeText, at: CGPoint(x: panel.maxX - 17, y: legendY), font: regularFont(9), color: Palette.muted,
                 alignment: .right, context: context)
    }

    private static func drawGrid(in plot: CGRect, context: CGContext) {
        context.saveGState()
        context.setStrokeColor(Palette.grid)
        context.setLineWidth(0.7)
        for step in 0...4 {
            let y = plot.minY + plot.height * CGFloat(step) / 4
            context.move(to: CGPoint(x: plot.minX, y: y))
            context.addLine(to: CGPoint(x: plot.maxX, y: y))
        }
        for step in 1...3 {
            let x = plot.minX + plot.width * CGFloat(step) / 4
            context.move(to: CGPoint(x: x, y: plot.minY))
            context.addLine(to: CGPoint(x: x, y: plot.maxY))
        }
        context.strokePath()
        context.restoreGState()
    }

    private static func drawCloud(
        fast: [Double?],
        slow: [Double?],
        xPosition: (Int) -> CGFloat,
        yPosition: (Double) -> CGFloat,
        context: CGContext
    ) {
        guard fast.count > 1 else { return }
        for index in 0..<(fast.count - 1) {
            guard let f0 = fast[index], let f1 = fast[index + 1],
                  let s0 = slow[index], let s1 = slow[index + 1] else { continue }
            let d0 = f0 - s0
            let d1 = f1 - s1
            let x0 = xPosition(index)
            let x1 = xPosition(index + 1)
            if d0 == 0 || d1 == 0 || (d0 > 0) == (d1 > 0) {
                let bullish = (d0 + d1) >= 0
                fillPolygon([
                    CGPoint(x: x0, y: yPosition(f0)), CGPoint(x: x1, y: yPosition(f1)),
                    CGPoint(x: x1, y: yPosition(s1)), CGPoint(x: x0, y: yPosition(s0))
                ], color: bullish ? Palette.bullishCloud : Palette.bearishCloud, context: context)
            } else {
                let ratio = min(1, max(0, d0 / (d0 - d1)))
                let crossX = x0 + (x1 - x0) * CGFloat(ratio)
                let crossPrice = f0 + (f1 - f0) * ratio
                let cross = CGPoint(x: crossX, y: yPosition(crossPrice))
                fillPolygon([
                    CGPoint(x: x0, y: yPosition(f0)), cross, cross,
                    CGPoint(x: x0, y: yPosition(s0))
                ], color: d0 > 0 ? Palette.bullishCloud : Palette.bearishCloud, context: context)
                fillPolygon([
                    cross, CGPoint(x: x1, y: yPosition(f1)), CGPoint(x: x1, y: yPosition(s1)), cross
                ], color: d1 > 0 ? Palette.bullishCloud : Palette.bearishCloud, context: context)
            }
        }
    }

    private static func drawCandles(
        _ candles: [Candle],
        xPosition: (Int) -> CGFloat,
        yPosition: (Double) -> CGFloat,
        slotWidth: CGFloat,
        context: CGContext
    ) {
        let bodyWidth = max(2, slotWidth * 0.56)
        for (index, candle) in candles.enumerated() {
            let color = candle.isBullish ? Palette.bullish : Palette.bearish
            let x = xPosition(index)
            context.setStrokeColor(color)
            context.setFillColor(color)
            context.setLineWidth(max(1, slotWidth * 0.12))
            context.move(to: CGPoint(x: x, y: yPosition(candle.low)))
            context.addLine(to: CGPoint(x: x, y: yPosition(candle.high)))
            context.strokePath()

            let openY = yPosition(candle.open)
            let closeY = yPosition(candle.close)
            let bodyHeight = max(1.6, abs(closeY - openY))
            let body = CGRect(x: x - bodyWidth / 2, y: min(openY, closeY) - (bodyHeight - abs(closeY - openY)) / 2,
                              width: bodyWidth, height: bodyHeight)
            context.fill(body)
        }
    }

    private static func drawEMALines(
        fast: [Double?],
        slow: [Double?],
        xPosition: (Int) -> CGFloat,
        yPosition: (Double) -> CGFloat,
        context: CGContext
    ) {
        drawLine(values: fast, color: Palette.ema20, xPosition: xPosition, yPosition: yPosition, context: context)
        drawLine(values: slow, color: Palette.ema50, xPosition: xPosition, yPosition: yPosition, context: context)
    }

    private static func drawLine(
        values: [Double?],
        color: CGColor,
        xPosition: (Int) -> CGFloat,
        yPosition: (Double) -> CGFloat,
        context: CGContext
    ) {
        guard values.count > 1 else { return }
        let path = CGMutablePath()
        for index in values.indices {
            guard let value = values[index] else { continue }
            let point = CGPoint(x: xPosition(index), y: yPosition(value))
            if index == values.startIndex || values[index - 1] == nil {
                path.move(to: point)
            } else {
                path.addLine(to: point)
            }
        }
        context.addPath(path)
        context.setStrokeColor(color)
        context.setLineWidth(1.45)
        context.setLineJoin(.round)
        context.setLineCap(.round)
        context.strokePath()
    }

    private static func drawVolumes(_ candles: [Candle], in rect: CGRect, slotWidth: CGFloat, context: CGContext) {
        context.setStrokeColor(Palette.volumeBaseline)
        context.setLineWidth(0.7)
        context.move(to: CGPoint(x: rect.minX, y: rect.minY))
        context.addLine(to: CGPoint(x: rect.maxX, y: rect.minY))
        context.strokePath()

        let maxVolume = candles.map(\.volume).max() ?? 0
        guard maxVolume > 0 else { return }
        let barWidth = max(2, slotWidth * 0.56)
        for (index, candle) in candles.enumerated() {
            let x = rect.minX + (CGFloat(index) + 0.5) * slotWidth
            let height = rect.height * CGFloat(candle.volume / maxVolume)
            let bar = CGRect(x: x - barWidth / 2, y: rect.minY, width: barWidth, height: height)
            context.setFillColor(candle.isBullish ? Palette.volumeBullish : Palette.volumeBearish)
            context.fill(bar)
        }
    }

    private static func drawBarIndexLabels(count: Int, xPosition: (Int) -> CGFloat, panel: CGRect, context: CGContext) {
        let labelY = panel.minY + 12
        let indices = Array(Set((0...4).map { Int((Double(count - 1) * Double($0) / 4).rounded()) })).sorted()
        for index in indices {
            let label = String(format: "K%02d", index + 1)
            let alignment: TextAlignment = index == 0 ? .left : index == count - 1 ? .right : .center
            drawText(label, at: CGPoint(x: xPosition(index), y: labelY), font: regularFont(8), color: Palette.muted,
                     alignment: alignment, context: context)
        }
    }

    private enum TextAlignment {
        case left
        case center
        case right
    }

    private static func drawText(
        _ value: String,
        at point: CGPoint,
        font: CTFont,
        color: CGColor,
        alignment: TextAlignment = .left,
        context: CGContext
    ) {
        let attributes: [NSAttributedString.Key: Any] = [
            NSAttributedString.Key(kCTFontAttributeName as String): font,
            NSAttributedString.Key(kCTForegroundColorAttributeName as String): color
        ]
        let line = CTLineCreateWithAttributedString(NSAttributedString(string: value, attributes: attributes))
        let width = CGFloat(CTLineGetTypographicBounds(line, nil, nil, nil))
        let x: CGFloat
        switch alignment {
        case .left: x = point.x
        case .center: x = point.x - width / 2
        case .right: x = point.x - width
        }
        context.saveGState()
        context.textMatrix = .identity
        context.textPosition = CGPoint(x: x, y: point.y)
        CTLineDraw(line, context)
        context.restoreGState()
    }

    private static func fillPolygon(_ points: [CGPoint], color: CGColor, context: CGContext) {
        guard let first = points.first else { return }
        let path = CGMutablePath()
        path.move(to: first)
        for point in points.dropFirst() { path.addLine(to: point) }
        path.closeSubpath()
        context.addPath(path)
        context.setFillColor(color)
        context.fillPath()
    }

    private static func regularFont(_ size: CGFloat) -> CTFont {
        CTFontCreateWithName("HelveticaNeue" as CFString, size, nil)
    }

    private static func boldFont(_ size: CGFloat) -> CTFont {
        CTFontCreateWithName("HelveticaNeue-Bold" as CFString, size, nil)
    }
}

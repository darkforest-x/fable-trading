import SwiftUI

/// Include every visible historical bar plus the preceding close. A correction in the
/// middle of the buffer must invalidate geometry even if the count and endpoints match.
struct CandleViewport: Equatable {
    let history: ArraySlice<Candle>
    let previousClose: Double?
    let period: Double
    let firstTime: Double
    let plot: CGRect
    let spacing: CGFloat
    let right: CGFloat
    let low: Double
    let high: Double
    let logarithmic: Bool

    init(mapper: ChartCoordinateMapper, range: ClosedRange<Int>) {
        history = mapper.bars[range]
        previousClose = range.lowerBound > 0 ? mapper.bars[range.lowerBound - 1].close : nil
        period = mapper.periodSeconds
        firstTime = mapper.firstTime
        plot = mapper.plot
        spacing = mapper.spacing
        right = mapper.rightBarPos
        low = mapper.priceLow
        high = mapper.priceHigh
        logarithmic = mapper.isLogScale
    }
}

struct HistoricalCandleLayer: View, Equatable {
    struct Style: Equatable {
        let scale: CGFloat
        let candleStyle: CandleStyleSettings
        let hollow: Bool
        let appearance: CandleAppearance
        let keyWindows: [V19KeyWindow]
        let keyColor: Color
        let ordinary: UInt32
        let monday: UInt32
        var highlightsMonday = true
        var tintCustomMonday = false
    }

    let viewport: CandleViewport
    let style: Style
    let draw: (inout GraphicsContext) -> Void

    static func == (lhs: Self, rhs: Self) -> Bool {
        lhs.style == rhs.style && lhs.viewport == rhs.viewport
    }

    var body: some View {
        Canvas(rendersAsynchronously: false) { ctx, _ in draw(&ctx) }
    }
}

extension DesktopCandleCanvas {
    @ViewBuilder
    func historyLayer(mapper: ChartCoordinateMapper, range: ClosedRange<Int>) -> some View {
        let settings = config.wrappedValue
        let style = HistoricalCandleLayer.Style(
            scale: effectiveDisplayScale, candleStyle: candleStyle, hollow: settings.hollowBullCandles,
            appearance: candleAppearance, keyWindows: candleKeyWindows,
            keyColor: candleAppearance.keyColor(in: palette), ordinary: indicatorSettings.cloudV19.ordinaryCandleHex,
            monday: indicatorSettings.cloudV19.mondayCandleHex, highlightsMonday: highlightsMondayCandles,
            tintCustomMonday: tintsCustomMondayCandles)
        HistoricalCandleLayer(viewport: CandleViewport(mapper: mapper, range: range), style: style) { ctx in
            drawCandles(ctx: &ctx, mapper: mapper, range: range)
        }.equatable()
    }
}

import SwiftUI
import XCTest
@testable import SpikeDesktop

final class SpikeTPOOverlayTests: XCTestCase {
    private let start = 1_781_496_000.0  // NY midnight, June 15 2026

    private func profile(count: Int, missing: Int? = nil) throws -> SpikeTPOProfile {
        let bars = (0..<count).filter { $0 != missing }.map { index -> Candle in
            let low = index < 5 ? 10.0 : 18.0
            let high = index < 4 ? 12.0 : 20.0
            return Candle(time: start + Double(index) * 1800, open: low, high: high, low: low, close: high)
        }
        return try XCTUnwrap(SpikeTPOProfileEngine.profiles(
            from: bars, cutoffTime: start + Double(count) * 1800
        ).first)
    }

    func testReplaySeekCannotPaintAFutureDistributionOrIncompleteSession() throws {
        let current = try profile(count: 12)
        let cutoff = start + 12 * 1800
        XCTAssertEqual(TPOChartOverlay.interval(current, cutoff: cutoff), start..<cutoff)
        XCTAssertNil(TPOChartOverlay.interval(current, cutoff: cutoff - 1))
        XCTAssertNil(TPOChartOverlay.interval(try profile(count: 48), cutoff: cutoff))
        XCTAssertNil(TPOChartOverlay.interval(try profile(count: 12, missing: 8), cutoff: nil))
        for n in [1, 2, 8, 18, 47, 48, 16, 3] {
            let frame = try profile(count: n)
            let cursor = start + Double(n) * 1800
            XCTAssertEqual(TPOChartOverlay.interval(frame, cutoff: cursor)?.upperBound, cursor)
            XCTAssertEqual(frame.isForming, n < 48)
        }
    }

    @MainActor
    func testCanvasLayersTrackPanZoomAndRespectPlotClipping() throws {
        let value = try profile(count: 48)
        XCTAssertEqual(value.singlePrintRanges.count, 1)
        let bars = [Candle(time: start, open: 10, high: 12, low: 10, close: 12)]
        let plot = CGRect(x: 10, y: 10, width: 480, height: 240)
        func columns(_ layers: Int, _ spacing: CGFloat, _ right: CGFloat, logScale: Bool = false) throws -> [Int] {
            let mapper = ChartCoordinateMapper(
                bars: bars, periodSeconds: 1800, plot: plot, spacing: spacing, rightBarPos: right,
                priceLow: 8, priceHigh: 22, isLogScale: logScale
            )
            let canvas = Canvas { ctx, _ in
                TPOChartOverlay.draw(
                    ctx: &ctx, mapper: mapper, profiles: [value], cutoff: nil,
                    heatmap: layers & 1 != 0, singlePrints: layers & 2 != 0, valueMigration: layers & 4 != 0,
                    palette: logScale ? .light : .dark, font: .system(size: 10)
                )
            }.frame(width: 500, height: 260)
            let image = try XCTUnwrap(ImageRenderer(content: canvas).cgImage)
            var bytes = [UInt8](repeating: 0, count: 500 * 260 * 4)
            try bytes.withUnsafeMutableBytes { target in
                let context = try XCTUnwrap(CGContext(
                    data: target.baseAddress, width: 500, height: 260, bitsPerComponent: 8, bytesPerRow: 2000,
                    space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
                ))
                context.draw(image, in: CGRect(x: 0, y: 0, width: 500, height: 260))
            }
            return (0..<500).filter { x in
                (0..<260).contains { y in bytes[(y * 500 + x) * 4 + 3] > 0 }
            }
        }
        XCTAssertTrue(try columns(0, 6, 64).isEmpty)
        for layer in [1, 2, 4, 7] {
            let base = try columns(layer, 6, 64)
            XCTAssertFalse(base.isEmpty)
            for step in [1, 2, 3, 4, 5, 3, 0] {
                let panned = try columns(layer, 6, 64 + CGFloat(step))
                XCTAssertEqual(panned, base.map { $0 - 6 * step })
            }
        }
        for scale in 3...8 {
            let zoomed = try columns(2, CGFloat(scale), 55, logScale: true)
            XCTAssertEqual(Double(zoomed.count), Double(scale * 48), accuracy: 2)
        }
        let clipped = try columns(7, 15, 38, logScale: true)
        XCTAssertEqual(clipped.first, 10)
        XCTAssertEqual(clipped.last, 489)
    }
}

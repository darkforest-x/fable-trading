import Foundation
import ImageIO
import XCTest
@testable import SpikeDesktop

final class RadarChartSheetTests: XCTestCase {
    private let alignedStart = floor(1_700_000_000 / 43_200) * 43_200

    func testRenderProducesA1360By880PNG() throws {
        let data = try RadarChartSheet.render(frames(candleCount: 120))
        XCTAssertGreaterThan(data.count, 1_000)
        XCTAssertEqual(Array(data.prefix(8)), [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])

        guard let source = CGImageSourceCreateWithData(data as CFData, nil),
              let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else {
            return XCTFail("Expected a decodable PNG image")
        }
        XCTAssertEqual(CGImageSourceGetType(source) as String?, "public.png")
        XCTAssertEqual(image.width, 1_360)
        XCTAssertEqual(image.height, 880)
    }

    func testRejectsWrongFrameCountAndInsufficientHistory() {
        let valid = frames(candleCount: 100)
        XCTAssertThrowsError(try RadarChartSheet.render(Array(valid.dropLast())))

        var short = valid
        short[1] = Array(short[1].suffix(49))
        XCTAssertThrowsError(try RadarChartSheet.render(short))
    }

    func testRejectsUnconfirmedInvalidAndNonContinuousCandles() {
        let valid = frames(candleCount: 100)

        var unconfirmed = valid
        let candle = unconfirmed[0][50]
        unconfirmed[0][50] = Candle(time: candle.time, open: candle.open, high: candle.high, low: candle.low,
                                   close: candle.close, volume: candle.volume, confirmed: false)
        XCTAssertThrowsError(try RadarChartSheet.render(unconfirmed))

        var invalid = valid
        let malformed = invalid[1][42]
        invalid[1][42] = Candle(time: malformed.time, open: malformed.open, high: malformed.low,
                                low: malformed.low, close: malformed.close, volume: malformed.volume)
        XCTAssertThrowsError(try RadarChartSheet.render(invalid))

        var gap = valid
        gap[2].remove(at: 40)
        XCTAssertThrowsError(try RadarChartSheet.render(gap))

        var outOfOrder = valid
        outOfOrder[3].swapAt(20, 21)
        XCTAssertThrowsError(try RadarChartSheet.render(outOfOrder))
    }

    func testRejectsTimestampOutsideThePeriodGrid() {
        var badTime = frames(candleCount: 100)
        let candle = badTime[0][0]
        badTime[0][0] = Candle(time: candle.time + 1, open: candle.open, high: candle.high, low: candle.low,
                               close: candle.close, volume: candle.volume)
        XCTAssertThrowsError(try RadarChartSheet.render(badTime))
    }

    private func frames(candleCount: Int) -> [[Candle]] {
        MarketRadar.periods.map { period in
            (0..<candleCount).map { index in
                let time = alignedStart + Double(index) * period.seconds
                let base = 100 + Double(index) * 0.12 + sin(Double(index) / 5) * 1.8
                let open = base + (index.isMultiple(of: 2) ? -0.28 : 0.22)
                let close = base + (index.isMultiple(of: 2) ? 0.30 : -0.25)
                let high = max(open, close) + 0.65
                let low = min(open, close) - 0.65
                let volume = Double(index % 17 + 1) * 125
                return Candle(time: time, open: open, high: high, low: low, close: close, volume: volume)
            }
        }
    }
}

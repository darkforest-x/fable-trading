import XCTest
@testable import SpikeDesktop

final class SpikeTPOWindowTests: XCTestCase {
    private let start = 1_781_496_000.0

    func testCoverageUsesExclusiveOpenTimeEndAndKeepsOnlyClosedBlocks() throws {
        let cutoff = start + 3 * 1800 + 900
        let window = try XCTUnwrap(SpikeTPOWindow.make(start: start, end: start + 14_400, cutoff: cutoff))
        XCTAssertEqual(window.range, (start - 86_400)..<(start + 3 * 1800))
        func candle(_ index: Int) -> Candle {
            Candle(time: start + Double(index) * 1800, open: 1, high: 2, low: 1, close: 2)
        }
        let bars = (-48..<3).map(candle)
        XCTAssertEqual(window.admitted(bars + [candle(3)]), bars)
        XCTAssertNil(window.missingRange(in: bars))
        XCTAssertEqual(window.missingRange(in: Array(bars.dropLast())), (start + 3600)..<(start + 5400))
        XCTAssertEqual(window.missingRange(in: Array(bars.dropFirst())), (start - 86400)..<(start - 84600))
        var missing = bars
        missing[8].confirmed = false
        XCTAssertEqual(window.missingRange(in: missing), window.range)
    }

    func testPannedRightEdgeUsesWholeSessionButNeverLaterThanReplay() throws {
        let window = try XCTUnwrap(SpikeTPOWindow.make(start: start + 3600, end: start + 7200, cutoff: start + 172800))
        XCTAssertEqual(window.range.upperBound, start + 86400)
        XCTAssertFalse(window.clipped)
        let long = try XCTUnwrap(SpikeTPOWindow.make(start: start - 800 * 86400, end: start, cutoff: start))
        XCTAssertTrue(long.clipped)
        XCTAssertLessThan(long.range.upperBound - long.range.lowerBound, 64 * 300 * 1800)
        XCTAssertNil(SpikeTPOWindow.make(start: start, end: start + 3600, cutoff: start - 1800))
    }
}

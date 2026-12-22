import SwiftUI
import XCTest
@testable import SpikeDesktop

final class WeeklyPriceTagTests: XCTestCase {
    private func week(_ offset: Double, high: Double, low: Double, ready: Bool = true) -> MondayLevelsPayload {
        let start = 1_796_011_200.0 + offset * 604_800
        return MondayLevelsPayload(
            symbol: "ETH-USDT-SWAP", timezone: "America/New_York", week: String(offset),
            startMs: start * 1000, endMs: (start + 86400) * 1000, expiresMs: (start + 604800) * 1000,
            state: ready ? "ready" : "building", high: high, low: low, highMs: nil, lowMs: nil,
            upper: high + (high - low) * 0.618, lower: low - (high - low) * 0.618,
            displayPrevious: nil, currentWeek: nil
        )
    }

    func testExtensionColorsAreIndependentOfModelThemeCloudAndTags() throws {
        let old = week(0, high: 1540, low: 1400)
        let latest = week(1, high: 1490, low: 1365)
        let calendar = LevelProjection.mondayLines(payload: latest, historicalWeeks: [old],
            showInternal: true, palette: .playbookOcean)
        let months = [0, 1].map { i in
            MonthFirstWeekRange(month: "2026-1\(i)", startMs: 1_790_000_000_000 + Double(i) * 2_600_000_000,
                readyMs: 1_790_604_800_000 + Double(i) * 2_600_000_000,
                expiresMs: 1_792_600_000_000 + Double(i) * 2_600_000_000,
                high: 2600, low: 2300, upper: 2785.4, lower: 2114.6)
        }
        let monthly = LevelProjection.monthLines(ranges: months, palette: .warmPaper).0
        let boxes = [StructureRange(highTime: 2, high: 1422, lowTime: 1, low: 1350, readyTime: 3),
                     StructureRange(highTime: 5, high: 1390, lowTime: 6, low: 1302, readyTime: 7)]
        let weeks = [old, latest].map { w in
            V19WeekRange(weekKey: w.week, startTime: w.startMs / 1000, readyTime: w.endMs / 1000,
                         expiresTime: w.expiresMs / 1000, high: w.high!, low: w.low!)
        }
        let monday = V6MondayLevelProjection.lines(weeks: weeks, cutoffTime: nil, palette: .light, mondayWicks: [:])
        let red = Color(hex: 0xF23645), green = Color(hex: 0x089981)
        for cloudWidth: CGFloat? in [nil, 1.5] {
            var settings = StructureRangeSettings.default
            settings.showHistory = true
            settings.showLabels = cloudWidth != nil
            let structural = StructureRangeOverlay.lines(ranges: boxes, left: 0, right: 9,
                settings: settings, palette: .playbookOcean, cloudWidth: cloudWidth)
            let groups = [calendar, monthly, monday, structural]
            let lines = groups.flatMap { $0 }
            let unified = RangeExtensionInk(lines: lines, enabled: true)
            let original = RangeExtensionInk(lines: lines, enabled: false)
            for series in groups {
                let edges = series.filter { $0.title.contains("1.618") }
                XCTAssertEqual(edges.map { unified.colors(for: $0).stroke },
                               [red.opacity(0.36), green.opacity(0.36), red, green])
                for item in series {
                    XCTAssertEqual(original.colors(for: item).stroke, item.color)
                    XCTAssertEqual(original.colors(for: item).axis, item.axisPriceColor)
                    if !item.title.contains("1.618") {
                        XCTAssertEqual(unified.colors(for: item).stroke, item.color)
                        XCTAssertEqual(unified.colors(for: item).axis, item.axisPriceColor)
                    }
                    XCTAssertEqual(unified.colors(for: item).axis == nil, item.axisPriceColor == nil)
                }
            }
            let upper = try XCTUnwrap(calendar.last { $0.id.hasSuffix("-u1618") })
            XCTAssertEqual(unified.colors(for: upper).axis, red)
            let lower = try XCTUnwrap(calendar.last { $0.id.hasSuffix("-l1618") })
            XCTAssertEqual(unified.colors(for: lower).axis, green)
        }
    }

    func testOnlyLatestReadyRangeGetsAxisPrices() {
        let previous = week(0, high: 1540, low: 1400)
        let latest = week(1, high: 1490.25, low: 1365.75)
        let forming = week(2, high: 1695, low: 1480, ready: false)
        func tags(cutoff: Double? = nil, bounds: Bool = true) -> [Double] {
            LevelProjection.mondayLines(payload: forming, historicalWeeks: [latest, previous],
                showInternal: true, palette: .dark, cutoffTime: cutoff, showBounds: bounds)
                .filter { $0.axisPriceColor != nil }.map(\.price)
        }
        XCTAssertEqual(tags(), [latest.upper!, latest.high!, latest.low!, latest.lower!])
        XCTAssertEqual(tags(bounds: false), [latest.upper!, latest.lower!])
        XCTAssertEqual(tags(cutoff: latest.endMs / 1000 - 1),
                       [previous.upper!, previous.high!, previous.low!, previous.lower!])
        XCTAssertTrue(tags(cutoff: previous.endMs / 1000 - 1).isEmpty)
    }
}

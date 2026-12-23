import XCTest
@testable import SpikeDesktop

final class TradeReferenceBoxTests: XCTestCase {
    private func mapper(log: Bool = false, width: CGFloat = 900) -> ChartCoordinateMapper {
        .init(bars: [], periodSeconds: 900, plot: CGRect(x: 12, y: 8, width: width, height: 500),
              spacing: 6, rightBarPos: 0, priceLow: 90, priceHigh: 110, isLogScale: log)
    }

    private func levels(long: Bool) -> [ChartOrderLevel] {
        [.init(id: .limit, price: 100, long: long),
         .init(id: .stop, price: long ? 98 : 102, long: long),
         .init(id: .target(0), price: long ? 104 : 96, long: long),
         .init(id: .target(1), price: long ? 108 : 92, long: long)]
    }

    func testLongAndShortJoinAtRealEntryEvenWhenBadgesAreDisplaced() throws {
        for long in [true, false] {
            for m in [mapper(), mapper(log: true)] {
                let layout = ChartOrderLayout(levels: levels(long: long), mapper: m, topInset: 350)
                XCTAssertTrue(layout.rows.contains { $0.y != $0.center })
                let box = try XCTUnwrap(layout.referenceBox(mapper: m))
                let profit = try XCTUnwrap(box.reward)
                let loss = try XCTUnwrap(box.risk)
                XCTAssertEqual(profit.minX, loss.minX)
                XCTAssertEqual(profit.width, loss.width)
                XCTAssertEqual(long ? profit.minY : profit.maxY, m.y(forPrice: long ? 104 : 96), accuracy: 0.001)
                XCTAssertEqual(long ? loss.maxY : loss.minY, m.y(forPrice: long ? 98 : 102), accuracy: 0.001)
                XCTAssertEqual(long ? profit.maxY : profit.minY, m.y(forPrice: 100), accuracy: 0.001)
                XCTAssertEqual(long ? loss.minY : loss.maxY, m.y(forPrice: 100), accuracy: 0.001)
            }
        }
    }

    func testTransientTargetAndEntryDriveTheBoxWithoutChangingTheDraft() throws {
        let m = mapper()
        let original = levels(long: true)
        func box(_ kind: ChartOrderLevel.Kind, _ price: Decimal) throws -> TradeReferenceBox {
            let layout = ChartOrderLayout(levels: original, mapper: m, topInset: 0, allowsProtection: true,
                                          moving: .init(id: kind, price: price, long: true))
            return try XCTUnwrap(layout.referenceBox(mapper: m))
        }
        XCTAssertEqual(try box(.target(0), 106).reward?.minY, m.y(forPrice: 106))
        XCTAssertEqual(try box(.target(1), 109).reward?.minY, m.y(forPrice: 104))
        XCTAssertEqual(try box(.stop, 95).risk?.maxY, m.y(forPrice: 95))
        XCTAssertEqual(try box(.limit, 101).risk?.minY, m.y(forPrice: 101))
        XCTAssertNil(try box(.stop, 102).risk)
        XCTAssertNil(try box(.target(0), 95).reward)
        XCTAssertEqual(original.map(\.price), [100, 98, 104, 108])
    }

    func testAutomaticFirstTargetKeepsCreationHandleAndPendingOrderHasNoBox() throws {
        let m = mapper(width: 260)
        let pending = ChartOrderLevel(id: .pending, price: 93, long: false)
        let layout = ChartOrderLayout(levels: Array(levels(long: true).prefix(2)) + [pending],
                                      mapper: m, topInset: 10, allowsProtection: true)
        let profit = try XCTUnwrap(layout.referenceBox(mapper: m, automaticTarget: 103)?.reward)
        XCTAssertEqual(profit.minY, m.y(forPrice: 103))
        XCTAssertTrue(m.plot.contains(profit))
        let handle = try XCTUnwrap(layout.handles.first)
        XCTAssertTrue(m.plot.contains(handle.frame))
        XCTAssertTrue(layout.hit(.init(x: handle.frame.midX, y: handle.frame.midY))?.creating == true)
        XCTAssertNil(ChartOrderLayout(levels: [pending], mapper: m, topInset: 0).referenceBox(mapper: m))
    }

    func testOffscreenPricesClipAndProfitStopHasNoLossFill() throws {
        let plot = mapper(width: 140).plot
        let box = TradeReferenceBox(plot: plot, right: 500, long: false, entryY: 80, stopY: -700, targetY: 700)
        XCTAssertTrue(plot.contains(try XCTUnwrap(box.reward)))
        XCTAssertEqual(box.reward?.maxY, plot.maxY)
        XCTAssertEqual(box.risk?.minY, plot.minY)
        XCTAssertNil(TradeReferenceBox(plot: plot, right: 100, long: true,
                                      entryY: -10, stopY: -5, targetY: -20).reward)
        XCTAssertNil(TradeReferenceBox(plot: plot, right: 100, long: false,
                                      entryY: 100, stopY: 120, targetY: 150).risk)
    }

    func testCompactBadgesExpandToLeftAndKeepRightEdgeWhenDragged() throws {
        let m = mapper()
        let inputs = levels(long: true)
        let idle = ChartOrderLayout(levels: inputs, mapper: m, topInset: 10)
        let band = try XCTUnwrap(idle.referenceBox(mapper: m)?.risk)
        XCTAssertEqual(band.width, 100)
        XCTAssertEqual(m.plot.maxX - band.maxX, 26)
        for row in idle.rows {
            XCTAssertLessThanOrEqual(row.frame.width, 115)
            let point = CGPoint(x: row.frame.midX, y: row.frame.midY)
            let hover = ChartOrderLayout(levels: inputs, mapper: m, topInset: 10, pointer: point)
            XCTAssertEqual(hover.hit(point)?.level.id, row.id)
            let expanded = try XCTUnwrap(hover.rows.first { $0.id == row.id })
            XCTAssertGreaterThan(expanded.frame.width, row.frame.width)
            XCTAssertEqual(expanded.frame.maxX, band.maxX)
            XCTAssertEqual(hover.referenceBox(mapper: m)?.risk, band)
        }
        let moving = ChartOrderLayout(levels: inputs, mapper: m, topInset: 10, moving: inputs[1])
        XCTAssertTrue(moving.rows.allSatisfy { $0.frame.width >= 175 })
    }

    func testChartCaptionsStayCompactInBothDirections() {
        for long in [true, false] {
            let captions = levels(long: long).map(\.caption)
            XCTAssertEqual(captions, [long ? "LMT ▲" : "LMT ▼", "SL", "TP1", "TP2"])
            XCTAssertEqual(ChartOrderLevel(id: .market, price: 100, long: long).caption, long ? "MKT ▲" : "MKT ▼")
            XCTAssertEqual(ChartOrderLevel(id: .pending, price: 100, long: long).caption, long ? "SIM LMT ▲" : "SIM LMT ▼")
        }
    }
}

import XCTest
@testable import SpikeDesktop

final class ChartOrderTests: XCTestCase {
    func testPendingDragFollowsAutomaticTiersWithoutOverwritingManualTargets() throws {
        let order = DesktopOrder.Pending(id: "id", symbol: "DEMO", side: "long", price: "95",
            stop: "90", revision: "r", quantity: "1", takeProfitPrices: ["110.68", "150"],
            takeProfitOverrides: [nil, "150"])
        let policy = DesktopOrder.Policy(slippageRate: "0.001", feeRate: "0.0005",
                                         takeProfits: [["3", "0.6"], ["5", "0.4"]])
        let basis = try XCTUnwrap(ProtectionEstimate.Basis(policy, step: "0.001"))
        let preview = try XCTUnwrap(ChartOrderLevel.pendingEstimate(order, basis: basis, tick: 0.01,
            moving: .init(id: .stop, price: 92, long: true)))
        XCTAssertEqual(preview.targets[0]?.price, Decimal(string: "104.67"))
        XCTAssertEqual(preview.targets[1]?.price, 150)
        XCTAssertEqual(order.stop, "90")
        XCTAssertEqual(order.takeProfitPrices, ["110.68", "150"])
    }

    func testPendingLevelsAreDistinctFromDraftAndCanBePickedWithLogScale() throws {
        let order = DesktopOrder.Pending(id: "id", symbol: "DEMO", side: "short", price: "103",
            stop: "105", revision: "r", takeProfitPrices: ["101", "99"])
        let levels = ChartOrderLevel.pendingLevels(order)
        XCTAssertEqual(levels.map(\.pendingLevel), [.entry, .stop, .target(0), .target(1)])
        let m = mapper(log: true)
        let layout = ChartOrderLayout(levels: levels, mapper: m, topInset: 10)
        XCTAssertNotNil(layout.referenceBox(mapper: m)?.reward)
        XCTAssertNotNil(layout.referenceBox(mapper: m)?.risk)
        for row in layout.rows {
            let center = CGPoint(x: row.frame.midX, y: row.frame.midY)
            let hit = try XCTUnwrap(layout.hit(center))
            XCTAssertEqual(hit.level, row.level)
            var drag = ChartOrderDrag(original: hit.level, start: center, period: .m15, tick: 0.05)
            drag.update(.init(x: center.x, y: center.y + 20), mapper: m)
            XCTAssertLessThan(try XCTUnwrap(drag.preview).price, row.level.price)
        }
        XCTAssertEqual(order.price, "103")
    }

    private func mapper(log: Bool = false) -> ChartCoordinateMapper {
        .init(bars: [], periodSeconds: 900, plot: CGRect(x: 0, y: 0, width: 720, height: 600),
              spacing: 6, rightBarPos: 0, priceLow: 95, priceHigh: 107, isLogScale: log)
    }

    private func decode<T: Decodable>(_ type: T.Type, _ json: String) throws -> T {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return try decoder.decode(type, from: Data(json.utf8))
    }

    func testCostAwareAutomaticLevelsAndTargetOverride() throws {
        let auto = try decode(DesktopOrder.AutoStop.self, """
            {"stop":"98","plan":{"entry":"100.05","stop":"98","take_profit_prices":["106.34","110.38"],
              "quantity":"1","notional":"100.05","margin":"20","leverage":5,"risk":"2.1"}}
            """)
        var draft = DesktopOrder.Draft()
        draft.stop = auto.stop
        let levels = ChartOrderLevel.levels(draft: draft, plan: auto.plan, adding: false)
        XCTAssertEqual(levels.map(\.id), [.market, .stop, .target(0), .target(1)])
        XCTAssertEqual(levels.map(\.price.description), ["100.05", "98", "106.34", "110.38"])
        draft.targets[0] = "105.7"
        draft.kind = "limit"
        draft.price = "99"
        let custom = ChartOrderLevel.levels(draft: draft, plan: auto.plan, adding: false)
        XCTAssertEqual(custom.map(\.price.description), ["99", "98", "105.7", "110.38"])
        XCTAssertEqual(ChartOrderLevel.levels(draft: draft, plan: nil, adding: true).map(\.id), [.limit])
        XCTAssertEqual(ChartOrderLevel.levels(draft: draft, plan: nil, adding: false).map(\.id), [.limit, .stop, .target(0)])
    }

    func testEmptyDraftProvidesIndependentProtectionHandlesWithoutCalculating1R() throws {
        var draft = DesktopOrder.Draft()
        draft.kind = "limit"
        draft.price = "100"
        let m = mapper()
        func layout(adding: Bool = false, editable: Bool = true) -> ChartOrderLayout {
            let levels = ChartOrderLevel.levels(draft: draft, plan: nil, adding: adding)
            return ChartOrderLayout(levels: levels, mapper: m, topInset: 40, allowsProtection: editable && !adding)
        }
        let empty = layout()
        XCTAssertEqual(empty.handles.map(\.kind), [.stop, .target(0)])
        XCTAssertEqual(empty.handles.map(\.title), ["SL", "TP"])
        let row = try XCTUnwrap(empty.rows.first)
        for handle in empty.handles {
            XCTAssertTrue(m.plot.contains(handle.frame))
            XCTAssertFalse(handle.frame.intersects(row.frame))
            let point = CGPoint(x: handle.frame.midX, y: handle.frame.midY)
            let hit = try XCTUnwrap(empty.hit(point))
            XCTAssertEqual(hit.level.id, handle.kind)
            XCTAssertTrue(hit.creating)
        }
        let entryHit = try XCTUnwrap(empty.hit(CGPoint(x: row.frame.midX, y: row.frame.midY)))
        XCTAssertEqual(entryHit.level.id, .limit)
        XCTAssertFalse(entryHit.creating)
        XCTAssertTrue(layout(adding: true).handles.isEmpty)
        XCTAssertTrue(layout(editable: false).handles.isEmpty)
        draft.targets[0] = "104"
        XCTAssertEqual(layout().handles.map(\.title), ["SL", "TP2"])
        draft.stop = "99"
        XCTAssertEqual(layout().handles.map(\.kind), [.target(1)])
        draft.targets[1] = "106"
        XCTAssertTrue(layout().handles.isEmpty)
        draft.targets[0] = ""
        XCTAssertEqual(layout().handles.map(\.kind), [.target(0)])
    }

    func testCreateFromDisplacedEntryTracksPointerAndNeverChangesEntry() throws {
        for m in [mapper(), mapper(log: true)] {
            let entry = ChartOrderLevel(id: .limit, price: 100, long: true)
            let layout = ChartOrderLayout(levels: [entry], mapper: m, topInset: 410, allowsProtection: true)
            let handle = try XCTUnwrap(layout.handles.first)
            let point = CGPoint(x: handle.frame.midX, y: handle.frame.midY)
            let hit = try XCTUnwrap(layout.hit(point))
            var drag = ChartOrderDrag(original: hit.level, start: point, period: .m15, tick: Decimal(0.05),
                                      creating: hit.creating)
            drag.update(point, mapper: m)
            XCTAssertNil(drag.preview)
            drag.update(CGPoint(x: point.x, y: m.y(forPrice: 98.078)), mapper: m)
            let stop = try XCTUnwrap(drag.preview)
            XCTAssertEqual(stop.price.description, "98.1")
            XCTAssertEqual(stop.id, .stop)
            XCTAssertEqual(entry.price, 100)
            let preview = ChartOrderLayout(levels: [entry], mapper: m, topInset: 410, allowsProtection: true,
                                           moving: stop)
            XCTAssertEqual(Set(preview.rows.map(\.id)), [.limit, .stop])
            XCTAssertEqual(preview.handles.map(\.kind), [.stop, .target(0)])
            drag.update(CGPoint(x: point.x, y: -5), mapper: m)
            XCTAssertNil(drag.preview)
        }
    }

    func testShortDraftCreatesProfitBelowAndStopAboveLimit() throws {
        var draft = DesktopOrder.Draft()
        draft.kind = "limit"
        draft.price = "100"
        draft.side = "short"
        let m = mapper(log: true)
        let layout = ChartOrderLayout(levels: ChartOrderLevel.levels(draft: draft, plan: nil, adding: false),
                                      mapper: m, topInset: 40, allowsProtection: true)
        for handle in layout.handles {
            let start = CGPoint(x: handle.frame.midX, y: handle.frame.midY)
            let hit = try XCTUnwrap(layout.hit(start))
            XCTAssertFalse(hit.level.long)
            let wrong: Double = handle.kind == .stop ? 98 : 102
            var drag = ChartOrderDrag(original: hit.level, start: start, period: .m15, tick: Decimal(0.05),
                                      creating: true)
            drag.update(CGPoint(x: start.x, y: m.y(forPrice: wrong)), mapper: m)
            XCTAssertNotNil(drag.preview)
            XCTAssertNotNil(drag.preview?.protectionIssue(entry: hit.level.price, targets: draft.targets))
            drag.update(CGPoint(x: start.x, y: m.y(forPrice: 200 - wrong)), mapper: m)
            XCTAssertNil(drag.preview?.protectionIssue(entry: hit.level.price, targets: draft.targets))
            XCTAssertEqual(drag.preview?.price, Decimal(200 - wrong))
        }
    }

    func testProtectionCannotCrossEntryOrTheOtherCustomTarget() {
        for long in [true, false] {
            let sign: Decimal = long ? 1 : -1
            let first = 100 + sign * 3
            let second = 100 + sign * 5
            let targets = [first.description, second.description]
            func issue(_ kind: ChartOrderLevel.Kind, _ price: Decimal) -> String? {
                ChartOrderLevel(id: kind, price: price, long: long).protectionIssue(entry: 100, targets: targets)
            }
            XCTAssertNotNil(issue(.stop, 100))
            XCTAssertNotNil(issue(.target(0), 100))
            XCTAssertNotNil(issue(.target(0), second + sign))
            XCTAssertNotNil(issue(.target(1), first))
            XCTAssertNil(issue(.stop, 100 - sign))
            XCTAssertNil(issue(.target(0), first))
            XCTAssertNil(issue(.target(1), second))
        }
    }

    func testMarketEntryCanStartProtectionButPendingCannot() {
        let m = mapper()
        let market = ChartOrderLevel.levels(draft: .init(), plan: nil, adding: false, reference: 101)
        XCTAssertEqual(market.map(\.id), [.market])
        let layout = ChartOrderLayout(levels: market, mapper: m, topInset: 0, allowsProtection: true)
        XCTAssertEqual(layout.handles.map(\.kind), [.stop, .target(0)])
        let pending = ChartOrderLevel(id: .pending, price: 100, long: false)
        XCTAssertTrue(ChartOrderLayout(levels: [pending], mapper: m, topInset: 0, allowsProtection: true).handles.isEmpty)
    }

    func testLabelsAvoidCollisionsAndDragUsesPriceScaleAndTick() {
        let levels = [ChartOrderLevel(id: .target(0), price: 111, long: true),
                      .init(id: .target(1), price: 112, long: true),
                      .init(id: .limit, price: 100, long: true),
                      .init(id: .stop, price: 90, long: true)]
        for m in [mapper(), mapper(log: true)] {
            let rows = ChartOrderLayout(levels: levels, mapper: m, topInset: 40).rows
            XCTAssertGreaterThan(rows[0].center, 40)
            XCTAssertLessThan(rows[3].center, 600)
            for index in 1..<rows.count {
                XCTAssertGreaterThanOrEqual(rows[index].center - rows[index - 1].center, 27)
            }
            let point = CGPoint(x: 120, y: m.y(forPrice: 104.082))
            XCTAssertEqual(levels[0].adjustedPrice(point, in: m, tick: Decimal(0.05)), "104.1")
            let start = CGPoint(x: 120, y: m.y(forPrice: 100) + 18)
            let end = CGPoint(x: 120, y: m.y(forPrice: 101) + 18)
            XCTAssertEqual(levels[2].adjustedPrice(end, from: start, in: m, tick: Decimal(0.05)), "101")
            XCTAssertNil(levels[0].adjustedPrice(CGPoint(x: 120, y: -1), in: m, tick: 1))
        }
        XCTAssertFalse(levels[0].isEditable(adding: true))
        XCTAssertTrue(levels[2].isEditable(adding: true))
        XCTAssertFalse(ChartOrderLevel(id: .pending, price: 101, long: false).isEditable(adding: false))
    }

    func testDraftDragCancelsOutsideAndKeepsAnOffsetLabelAnchoredToItsPrice() {
        let m = mapper()
        let level = ChartOrderLevel(id: .stop, price: 99, long: true)
        let start = CGPoint(x: 580, y: m.y(forPrice: 99) + 82)
        var drag = ChartOrderDrag(original: level, start: start, period: .m15, tick: Decimal(0.05))
        drag.update(start, mapper: m)
        XCTAssertNil(drag.preview)
        drag.update(CGPoint(x: 580, y: start.y - 50), mapper: m)
        XCTAssertEqual(drag.preview?.price, 100)
        drag.update(CGPoint(x: -2, y: start.y - 50), mapper: m)
        XCTAssertNil(drag.preview)
    }

    func testHistoryIsPaperOnlyAndDistinguishesMissingFromNegativeRealizedProfit() throws {
        let json = """
            {"mode":"paper","account_id":"desktop-paper","total":2,"items":[
             {"id":"a","symbol":"ETH-USDT-SWAP","side":"long","status":"open","opened":105,
              "entry":"100","notional":"2000","entry_fee":"1","realized_pnl":null},
             {"id":"b","symbol":"SOL-USDT-SWAP","side":"short","status":"closed","opened":97,"closed":103,
              "entry":"106","exit":"107","notional":"1060","entry_fee":"0.53","realized_pnl":"-11.2"}]}
            """
        let result = try decode(DesktopOrder.PaperHistoryPage.self, json).validated()
        XCTAssertNil(result.items[0].net)
        XCTAssertEqual(result.items[1].net?.description, "-11.2")
        for invalid in ["desktop-paper", "\"paper\""] {
            let other = json.replacingOccurrences(of: invalid, with: invalid == "\"paper\"" ? "\"okx_live\"" : "primary")
            let page = try decode(DesktopOrder.PaperHistoryPage.self, other)
            XCTAssertThrowsError(try page.validated())
        }
    }
}

import XCTest
@testable import SpikeDesktop

final class ChartOrderTests: XCTestCase {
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

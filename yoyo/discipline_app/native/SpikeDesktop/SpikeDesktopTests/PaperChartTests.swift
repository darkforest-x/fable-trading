import XCTest
@testable import SpikeDesktop

private let symbol = "ETH-USDT-SWAP"
private let identity = String(repeating: "e", count: 32)

private func chartSnapshot(long: Bool = true, stage: Bool = false, revision: String = "v1",
                           mode: String = "paper", account: String = "desktop-paper", age: Double = 0,
                           withPosition: Bool = true) -> DesktopOrder.Snapshot {
    let now = Date().timeIntervalSince1970
    let row = DesktopOrder.Position(id: identity, symbol: symbol, side: long ? "long" : "short",
        stop: long ? "98" : "102", entry: "100", remaining: stage ? "1.2" : "2",
        takeProfitPrices: long ? ["103", "105"] : ["97", "95"], stages: stage ? [0] : [],
        protectionRevision: revision)
    return .init(mode: mode, accountId: account, policyRevision: 1, serverTime: now,
                 privateError: nil, entryLimits: nil, positions: withPosition ? [row] : [],
                 quotes: [symbol: .init(bid: "100", ask: "100.05", last: "100", time: now - age)],
                 instruments: [symbol: .init(tick: "0.05", tradable: true)])
}

private final class ChartStub: PaperChartServing {
    var next = chartSnapshot(long: true)
    var changes: [PaperProtectionEdit] = []
    var reject = false
    func paperSnapshot(symbol: String) async throws -> DesktopOrder.Snapshot { next }
    func changePaperProtection(_ edit: PaperProtectionEdit) async throws {
        changes.append(edit)
        if reject { throw DesktopOrder.Failure("持仓保护已变化") }
    }
}

final class PaperChartTests: XCTestCase {
    private func mapper(_ low: Double = 95, _ high: Double = 107, log: Bool = false) -> ChartCoordinateMapper {
        .init(bars: [], periodSeconds: 900, plot: CGRect(x: 0, y: 0, width: 720, height: 600),
              spacing: 6, rightBarPos: 0, priceLow: low, priceHigh: high, isLogScale: log)
    }

    @MainActor func testPendingLineFollowsThePaperContractUntilItFillsOrContextChanges() async {
        let api = ChartStub()
        let chart = PaperChartSession(api: api)
        let eth = DesktopOrder.Pending(id: "test", symbol: symbol, side: "short", price: "105")
        let btc = DesktopOrder.Pending(id: "other", symbol: "BTC-USDT-SWAP", side: "long", price: "110")
        chart.activate(.init(tab: UUID(), symbol: symbol, period: .m15))
        api.next = chartSnapshot(withPosition: false)
        api.next.pending = [btc, eth]
        await chart.refresh()
        XCTAssertEqual(chart.pending, eth)
        XCTAssertNil(chart.position)
        api.next = chartSnapshot()
        await chart.refresh()
        XCTAssertNil(chart.pending)
        XCTAssertNotNil(chart.position)
        api.next.pending = [eth]
        await chart.refresh()
        chart.activate(nil)
        XCTAssertNil(chart.pending)
        chart.activate(.init(tab: UUID(), symbol: symbol, period: .m15))
        api.next = chartSnapshot(mode: "okx_live", account: "primary")
        api.next.pending = [eth]
        await chart.refresh()
        XCTAssertNil(chart.pending)
    }

    func testExposureUsesRemainingQuantityAndSideAndHidesCompletedTiers() throws {
        let buy = try XCTUnwrap(PaperChartPosition(chartSnapshot(stage: true), symbol: symbol))
        let sell = try XCTUnwrap(PaperChartPosition(chartSnapshot(long: false), symbol: symbol))
        XCTAssertEqual(buy.floatingPnL(at: 103), 3.6)
        XCTAssertEqual(sell.floatingPnL(at: 103), -6)
        XCTAssertEqual(sell.floatingPnL(at: 98), 4)
        XCTAssertEqual(buy.levels, [.entry, .stop, .target(1)])
        XCTAssertNil(PaperProtectionEdit(position: buy, level: .target(0), price: 104))
        XCTAssertNil(PaperChartPosition(chartSnapshot(mode: "okx_live"), symbol: symbol))
        XCTAssertNil(PaperChartPosition(chartSnapshot(account: "primary"), symbol: symbol))
        XCTAssertNil(PaperChartPosition(chartSnapshot(), symbol: "BTC-USDT-SWAP"))
    }

    func testDirectionAndTickValidationAndSinglePriceEncoding() throws {
        let buy = try XCTUnwrap(PaperChartPosition(chartSnapshot(), symbol: symbol))
        let sell = try XCTUnwrap(PaperChartPosition(chartSnapshot(long: false), symbol: symbol))
        XCTAssertEqual(buy.rounded(98.777), 98.8)
        XCTAssertEqual(buy.rounded(103.071), 103.05)
        for (pos, illegal) in [(buy, [97, 100, 101]), (sell, [103, 100, 99])] {
            for price in illegal { XCTAssertNotNil(pos.reason(.stop, price: Decimal(price))) }
            XCTAssertNil(PaperProtectionEdit(position: pos, level: .entry, price: 99))
            XCTAssertNil(PaperProtectionEdit(position: pos, level: .stop, price: pos.stop))
        }
        XCTAssertNil(buy.reason(.stop, price: 99))
        XCTAssertNil(sell.reason(.stop, price: 101))
        XCTAssertNotNil(sell.reason(.target(0), price: 95))
        XCTAssertNotNil(buy.reason(.target(1), price: 102))
        let edit = try XCTUnwrap(PaperProtectionEdit(position: sell, level: .target(1), price: 94))
        let body = try XCTUnwrap(JSONSerialization.jsonObject(with: DesktopOrderService.encode(edit.body)) as? [String: Any])
        XCTAssertEqual(body["confirmed_live"] as? Bool, false)
        XCTAssertEqual(body["protection_revision"] as? String, "v1")
        XCTAssertNil(body["stop"])
        let tiers = try XCTUnwrap(body["take_profits"] as? [Any])
        XCTAssertTrue(tiers[0] is NSNull)
        XCTAssertEqual(tiers[1] as? String, "94")
    }

    func testPlotLineAndBadgeDragAcrossLinearAndLogScales() throws {
        let p = try XCTUnwrap(PaperChartPosition(chartSnapshot(), symbol: symbol))
        for m in [mapper(), mapper(log: true)] {
            let layout = PaperChartLayout(p, mapper: m)
            XCTAssertNil(layout.hit(CGPoint(x: 25, y: m.y(forPrice: 100))))
            let point = CGPoint(x: 25, y: m.y(forPrice: 98))
            let row = try XCTUnwrap(layout.hit(point))
            XCTAssertEqual(row.id, .stop)
            XCTAssertEqual(layout.hit(.init(x: row.rect.midX, y: row.rect.midY))?.id, .stop)
            var drag = PaperChartDrag(row: row, point: point, position: p)
            drag.update(CGPoint(x: 40, y: point.y + 1), mapper: m, position: p)
            XCTAssertEqual(drag.preview, p.stop)
            for value in [98.25, 98.75, 99.15] {
                drag.update(.init(x: 25, y: m.y(forPrice: value)), mapper: m, position: p)
                XCTAssertEqual(NSDecimalNumber(decimal: drag.preview).doubleValue, value, accuracy: 0.00001)
            }
            drag.update(.init(x: 25, y: -3), mapper: m, position: p)
            XCTAssertTrue(drag.outside)
        }
    }

    func testPositionAndDraftDockAtSameEdgeAndDetailsNeverMoveBand() throws {
        let position = try XCTUnwrap(PaperChartPosition(chartSnapshot(), symbol: symbol))
        let m = mapper()
        let idle = PaperChartLayout(position, mapper: m)
        let band = try XCTUnwrap(idle.referenceBox(long: true)?.reward)
        XCTAssertEqual(band.maxX, m.plot.maxX - 26)
        XCTAssertLessThanOrEqual(band.width, 100)
        for row in idle.rows {
            XCTAssertFalse(row.detailed)
            XCTAssertLessThanOrEqual(row.rect.width, 122)
            let point = CGPoint(x: row.rect.midX, y: row.rect.midY)
            let hover = PaperChartLayout(position, mapper: m, pointer: point)
            XCTAssertEqual(hover.rows.filter(\.detailed).map(\.id), [row.id])
            XCTAssertEqual(hover.referenceBox(long: true)?.reward, band)
            let detail = try XCTUnwrap(hover.rows.first(where: \.detailed))
            XCTAssertEqual(detail.rect.maxX, band.maxX)
            XCTAssertGreaterThan(detail.rect.width, row.rect.width)
        }
    }

    func testBoxUsesFirstUnfilledTierAndTracksPaperDrag() throws {
        let m = mapper(log: true)
        for long in [true, false] {
            for stage in [true, false] {
                let position = try XCTUnwrap(PaperChartPosition(chartSnapshot(long: long, stage: stage), symbol: symbol))
                let layout = PaperChartLayout(position, mapper: m, topInset: 290)
                let reward = try XCTUnwrap(layout.referenceBox(long: long)?.reward)
                let target = long ? (stage ? 105.0 : 103.0) : (stage ? 95.0 : 97.0)
                XCTAssertEqual(long ? reward.minY : reward.maxY, m.y(forPrice: target), accuracy: 0.001)
                let row = try XCTUnwrap(layout.rows.first { $0.id == .stop })
                var drag = PaperChartDrag(row: row, point: .zero, position: position)
                drag.preview = long ? 99 : 101
                let changed = PaperChartLayout(position, mapper: m, drag: drag)
                let risk = try XCTUnwrap(changed.referenceBox(long: long)?.risk)
                XCTAssertEqual(long ? risk.maxY : risk.minY, m.y(forPrice: long ? 99 : 101), accuracy: 0.001)
            }
        }
    }

    func testBadgesRemainDistinctAtZoomExtremes() throws {
        let pos = try XCTUnwrap(PaperChartPosition(chartSnapshot(), symbol: symbol))
        for m in [mapper(99, 101), mapper(1, 1000)] {
            let layout = PaperChartLayout(pos, mapper: m, topInset: 190)
            XCTAssertGreaterThanOrEqual(layout.rows[0].rect.minY, 190)
            XCTAssertEqual(layout.rows.count, 4)
            for (before, after) in zip(layout.rows, layout.rows.dropFirst()) {
                XCTAssertLessThan(before.rect.maxY, after.rect.minY)
            }
            for row in layout.rows {
                XCTAssertTrue(m.plot.contains(row.rect))
                if row.id != .entry {
                    XCTAssertEqual(layout.hit(.init(x: row.rect.midX, y: row.rect.midY))?.id, row.id)
                }
            }
        }
    }

    @MainActor func testChangedRevisionStalePriceAndAccountInvalidateGestures() async throws {
        let api = ChartStub()
        let session = PaperChartSession(api: api)
        let context = PaperChartSession.Context(tab: UUID(), symbol: symbol, period: .h1)
        session.activate(context)
        await session.refresh()
        let original = try XCTUnwrap(session.position)
        let edit = try XCTUnwrap(PaperProtectionEdit(position: original, level: .stop, price: 99))
        let row = try XCTUnwrap(PaperChartLayout(original, mapper: mapper()).rows.first { $0.id == .stop })
        session.drag = .init(row: row, point: .zero, position: original)
        api.next = chartSnapshot(stage: true, revision: "v2")
        await session.refresh()
        XCTAssertNil(session.drag)
        _ = await session.apply(edit, level: .stop, in: context)
        api.next = chartSnapshot(age: 20)
        await session.refresh()
        _ = await session.apply(edit, level: .stop, in: context)
        session.activate(nil)
        _ = await session.apply(edit, level: .stop, in: context)
        XCTAssertTrue(api.changes.isEmpty)
        XCTAssertNil(session.position)
        session.activate(context)
        api.next = chartSnapshot()
        await session.refresh()
        api.reject = true
        let notice = await session.apply(edit, level: .stop, in: context)
        XCTAssertEqual(notice, "持仓保护已变化")
        XCTAssertEqual(api.changes.count, 1)
        XCTAssertEqual(session.position?.stop, 98)
        api.next = chartSnapshot(withPosition: false)
        await session.refresh()
        XCTAssertNil(session.position)
    }
}

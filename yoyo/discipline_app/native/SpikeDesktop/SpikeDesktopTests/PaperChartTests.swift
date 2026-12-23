import XCTest
@testable import SpikeDesktop

private let symbol = "ETH-USDT-SWAP"
private let identity = String(repeating: "e", count: 32)

private func chartSnapshot(long: Bool = true, stage: Bool = false, revision: String = "v1",
                           mode: String = "paper", account: String = "desktop-paper", age: Double = 0,
                           withPosition: Bool = true, stop: String? = nil, remaining: String? = nil,
                           quantity: String? = "2", entryFee: String? = "0.2",
                           policy: DesktopOrder.Policy? = DesktopOrder.Policy(slippageRate: "0.002",
                               feeRate: "0.001", riskFraction: "0.05", takeProfits: [["1", "1"]]),
                           closeStep: String? = "0.01", mark: String = "100",
                           bid: String = "100", ask: String = "100.05") -> DesktopOrder.Snapshot {
    let now = Date().timeIntervalSince1970
    var row = DesktopOrder.Position(id: identity, symbol: symbol, side: long ? "long" : "short",
        stop: stop ?? (long ? "98" : "102"), entry: "100", remaining: remaining ?? (stage ? "1.2" : "2"),
        takeProfitPrices: long ? ["103", "105"] : ["97", "95"], stages: stage ? [0] : [],
        protectionRevision: revision, closeStep: closeStep, quantity: quantity, entryFee: entryFee, policy: policy)
    if mode == "okx_live" { row.protection = "exchange-verified"; row.protectionEditable = true }
    return .init(mode: mode, accountId: account, policyRevision: 1, serverTime: now,
                 privateError: nil, entryLimits: nil, positions: withPosition ? [row] : [],
                 quotes: [symbol: .init(bid: bid, ask: ask, last: mark, time: now - age)],
                 instruments: [symbol: .init(tick: "0.05", tradable: true)],
                 accountSynced: true, privateAt: now, chartWritable: true)
}

private final class ChartStub: PaperChartServing {
    var next = chartSnapshot(long: true)
    var changes: [PaperProtectionEdit] = []
    var amendments: [PaperPendingEdit] = []
    var liveCommands: [LiveChartCommand] = []
    var liveNext: DesktopOrder.Snapshot?
    func liveChartSnapshot(account: String, symbol: String) async throws -> DesktopOrder.Snapshot { next }
    func submitLiveChartChange(_ command: LiveChartCommand) async throws -> String {
        liveCommands.append(command)
        if reject { throw DesktopOrder.Failure("实盘委托已变化") }
        if let liveNext { next = liveNext }
        return "v2"
    }
    func amendPaperOrder(_ edit: PaperPendingEdit) async throws -> String {
        amendments.append(edit)
        if reject { throw DesktopOrder.Failure("挂单已变化") }
        let o = edit.order
        next.pending = [.init(id: o.id, symbol: o.symbol, side: o.side, price: edit.body.price,
                              expires: o.expires, stop: o.stop, revision: "v2", quantity: o.quantity,
                              takeProfitPrices: o.takeProfitPrices)]
        return "v2"
    }
    var reject = false
    func paperSnapshot(symbol: String) async throws -> DesktopOrder.Snapshot { next }
    func changePaperProtection(_ edit: PaperProtectionEdit) async throws {
        changes.append(edit)
        if reject { throw DesktopOrder.Failure("持仓保护已变化") }
    }
}

final class PaperChartTests: XCTestCase {
    @MainActor func testRestingPaperDragRequiresConfirmationAndUnchangedRevision() async throws {
        let api = ChartStub()
        let chart = PaperChartSession(api: api)
        let context = PaperChartSession.Context(tab: UUID(), symbol: symbol, period: .m15)
        chart.activate(context)
        let order = DesktopOrder.Pending(id: identity, symbol: symbol, side: "long", price: "99",
            expires: Date().timeIntervalSince1970 + 100, stop: "97", revision: "v1", quantity: "2",
            takeProfitPrices: ["103", "105"])
        api.next = chartSnapshot(withPosition: false)
        api.next.pending = [order]
        await chart.refresh()
        XCTAssertTrue(chart.canAmend)
        let entry = try PaperPendingEdit(order: order, level: .entry, price: 98)
        let tier = try PaperPendingEdit(order: order, level: .target(1), price: 106)
        let payload = try XCTUnwrap(JSONSerialization.jsonObject(with: DesktopOrderService.encode(tier.body)) as? [String: Any])
        XCTAssertEqual(payload["target"] as? String, "tier")
        XCTAssertEqual(payload["tier_index"] as? Int, 1)
        XCTAssertEqual(payload["confirmed_live"] as? Bool, false)
        XCTAssertEqual(payload["revision"] as? String, "v1")
        var scale = order
        scale.addTo = "parent"
        XCTAssertThrowsError(try PaperPendingEdit(order: scale, level: .stop, price: 98))
        chart.amendment = entry
        XCTAssertTrue(chart.cancelDrag())
        XCTAssertNil(chart.amendment)
        XCTAssertTrue(api.amendments.isEmpty)
        _ = await chart.amend(entry, in: context)
        XCTAssertEqual(chart.pending?.price, "98")
        XCTAssertEqual(chart.pending?.revision, "v2")
        _ = await chart.amend(tier, in: context)
        XCTAssertEqual(api.amendments.count, 1)
        chart.amendment = try PaperPendingEdit(order: XCTUnwrap(chart.pending), level: .stop, price: 96)
        api.next = chartSnapshot()
        await chart.refresh()
        XCTAssertNil(chart.amendment)
        XCTAssertFalse(chart.canAmend)
    }

    func testCloseEstimateUsesExecutableQuoteAndProratesEntryCosts() throws {
        let long = try XCTUnwrap(PaperChartPosition(chartSnapshot(remaining: "1", bid: "102"), symbol: symbol))
        XCTAssertEqual(long.estimatedClosePnL(quantity: 0.5), Decimal(string: "0.797102"))
        let short = try XCTUnwrap(PaperChartPosition(chartSnapshot(long: false, ask: "105"), symbol: symbol))
        XCTAssertEqual(short.estimatedClosePnL(quantity: 1), Decimal(string: "-5.41521"))
        XCTAssertNil(long.estimatedClosePnL(quantity: 2))
        XCTAssertNil(PaperChartPosition(chartSnapshot(entryFee: nil), symbol: symbol)?.estimatedClosePnL(quantity: 1))
        XCTAssertNil(PaperChartPosition(chartSnapshot(bid: "0"), symbol: symbol)?.estimatedClosePnL(quantity: 1))
    }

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

    func testBreakEvenIncludesOriginalEntryFeeSlippageAndOutwardTickRounding() throws {
        let buy = try XCTUnwrap(PaperChartPosition(chartSnapshot(mark: "101"), symbol: symbol))
        let sell = try XCTUnwrap(PaperChartPosition(chartSnapshot(long: false, mark: "99.5"), symbol: symbol))
        let minimalCosts = try XCTUnwrap(PaperChartPosition(chartSnapshot(
            policy: .init(slippageRate: "0.002", feeRate: "0.001"), closeStep: nil, mark: "101"), symbol: symbol))

        XCTAssertEqual(buy.breakEvenPrice, 100.45)
        XCTAssertEqual(sell.breakEvenPrice, 99.60)
        XCTAssertEqual(minimalCosts.breakEvenPrice, 100.45)
        XCTAssertFalse(buy.breakEvenSecured)
        XCTAssertFalse(sell.breakEvenSecured)

        let buyEdit = try XCTUnwrap(buy.breakEvenEdit)
        XCTAssertEqual(buyEdit.price, 100.45)
        XCTAssertEqual(buyEdit.body.stop, "100.45")
        XCTAssertNil(buyEdit.body.takeProfits)
        let sellEdit = try XCTUnwrap(sell.breakEvenEdit)
        XCTAssertEqual(sellEdit.price, 99.60)
        XCTAssertEqual(sellEdit.body.stop, "99.6")
        XCTAssertNil(sellEdit.body.takeProfits)
    }

    func testBreakEvenKeepsOriginalQuantityAfterPartialClose() throws {
        let position = try XCTUnwrap(PaperChartPosition(
            chartSnapshot(remaining: "0.5", quantity: "2", entryFee: "0.2", mark: "101"), symbol: symbol))

        XCTAssertEqual(position.remaining, 0.5)
        XCTAssertEqual(position.breakEvenPrice, 100.45)
        XCTAssertNotNil(position.breakEvenEdit)
    }

    func testBreakEvenNeverRepeatsSecuredStopOrMovesThroughMarket() throws {
        let securedLong = try XCTUnwrap(PaperChartPosition(
            chartSnapshot(stop: "100.5", mark: "101"), symbol: symbol))
        let securedShort = try XCTUnwrap(PaperChartPosition(
            chartSnapshot(long: false, stop: "99.55", mark: "99.5"), symbol: symbol))
        XCTAssertTrue(securedLong.breakEvenSecured)
        XCTAssertTrue(securedShort.breakEvenSecured)
        XCTAssertNil(securedLong.breakEvenEdit)
        XCTAssertNil(securedShort.breakEvenEdit)

        let crossedLong = try XCTUnwrap(PaperChartPosition(
            chartSnapshot(mark: "100.4"), symbol: symbol))
        let crossedShort = try XCTUnwrap(PaperChartPosition(
            chartSnapshot(long: false, mark: "99.65"), symbol: symbol))
        XCTAssertFalse(crossedLong.breakEvenSecured)
        XCTAssertFalse(crossedShort.breakEvenSecured)
        XCTAssertNil(crossedLong.breakEvenEdit)
        XCTAssertNil(crossedShort.breakEvenEdit)
    }

    func testBreakEvenDoesNotGuessWhenCostInputsAreMissing() throws {
        let missingFee = try XCTUnwrap(PaperChartPosition(
            chartSnapshot(entryFee: nil, mark: "101"), symbol: symbol))
        let missingOriginal = try XCTUnwrap(PaperChartPosition(
            chartSnapshot(quantity: nil, mark: "101"), symbol: symbol))
        let missingPolicy = try XCTUnwrap(PaperChartPosition(
            chartSnapshot(policy: nil, mark: "101"), symbol: symbol))

        for position in [missingFee, missingOriginal, missingPolicy] {
            XCTAssertNil(position.breakEvenPrice)
            XCTAssertFalse(position.breakEvenSecured)
            XCTAssertNil(position.breakEvenEdit)
        }
    }

    func testCloseQuoteUsesSideSpecificExecutableQuote() throws {
        let buy = try XCTUnwrap(PaperChartPosition(chartSnapshot(), symbol: symbol))
        let sell = try XCTUnwrap(PaperChartPosition(chartSnapshot(long: false), symbol: symbol))
        let missingBuy = try XCTUnwrap(PaperChartPosition(chartSnapshot(bid: "0"), symbol: symbol))
        let malformedSell = try XCTUnwrap(PaperChartPosition(
            chartSnapshot(long: false, ask: "not-a-price"), symbol: symbol))

        XCTAssertEqual(buy.closeQuote, 100)
        XCTAssertEqual(sell.closeQuote, 100.05)
        XCTAssertNil(missingBuy.closeQuote)
        XCTAssertNil(malformedSell.closeQuote)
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

extension PaperChartTests {
    private var liveContext: PaperChartSession.Context {
        .init(tab: UUID(), symbol: symbol, period: .m15,
              account: .init(id: "primary", name: "QA", environment: "okx_live"))
    }

    private func liveSnapshot(pending: Bool, revision: String = "v1", price: String = "99",
                              stop: String? = nil, tp: String = "105") -> DesktopOrder.Snapshot {
        var snapshot = chartSnapshot(revision: revision, mode: "okx_live", account: "primary",
                                     withPosition: !pending, stop: stop)
        if pending {
            snapshot.pending = [.init(id: identity, symbol: symbol, side: "long", price: price,
                stop: stop ?? "97", revision: revision, quantity: "2", takeProfitPrices: ["103", tp])]
        }
        return snapshot
    }

    @MainActor func testLiveLimitAndAttachedTriggerDragsNeedOneExplicitConfirmationEach() async throws {
        for (level, price) in [(PaperLevel.entry, "98"), (.stop, "98"), (.target(1), "106")] {
            let api = ChartStub()
            let chart = PaperChartSession(api: api)
            let source = liveContext
            chart.activate(source)
            api.next = liveSnapshot(pending: true)
            await chart.refresh()
            XCTAssertTrue(chart.canAmend)
            let edit = try PaperPendingEdit(order: XCTUnwrap(chart.pending), level: level,
                                            price: XCTUnwrap(Decimal(string: price)))
            try chart.stageLive(edit)
            let review = try XCTUnwrap(chart.liveReview)
            XCTAssertTrue(api.liveCommands.isEmpty)
            _ = await chart.amend(edit, in: source)
            XCTAssertTrue(api.amendments.isEmpty)
            api.liveNext = liveSnapshot(pending: true, revision: "v2", price: level == .entry ? price : "99",
                stop: level == .stop ? price : "97", tp: level == .target(1) ? price : "105")
            let notice = await chart.confirmLive(review.id, in: source)
            XCTAssertTrue(notice?.contains("已更新") == true)
            _ = await chart.confirmLive(review.id, in: source)
            XCTAssertEqual(api.liveCommands.count, 1)
            let command = try XCTUnwrap(api.liveCommands.first)
            XCTAssertFalse(command.position)
            let data = try DesktopOrderService.encode(command.body)
            let json = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
            XCTAssertEqual(json["confirmed_live"] as? Bool, true)
            XCTAssertEqual(json["account_id"] as? String, "primary")
            XCTAssertEqual(json["request_id"] as? String, review.id)
            XCTAssertEqual(json["target"] as? String, edit.body.target)
            XCTAssertEqual(json["tier_index"] as? Int, edit.body.tierIndex)
            XCTAssertEqual(json["price"] as? String, price)
            XCTAssertEqual(command.body.revision, "v1")
        }
    }

    @MainActor func testLiveDragCancelledByEscapeSwitchReadOnlyOrStaleState() async throws {
        let api = ChartStub()
        let chart = PaperChartSession(api: api)
        let source = liveContext
        for action in 0...7 {
            chart.activate(source)
            api.next = liveSnapshot(pending: true)
            await chart.refresh()
            let order = try XCTUnwrap(chart.pending)
            XCTAssertThrowsError(try chart.stageLive(PaperPendingEdit(order: order, level: .stop, price: 96)))
            XCTAssertThrowsError(try chart.stageLive(PaperPendingEdit(order: order, level: .entry, price: 96)))
            XCTAssertThrowsError(try chart.stageLive(PaperPendingEdit(order: order, level: .target(0), price: 106)))
            try chart.stageLive(PaperPendingEdit(order: order, level: .stop, price: 98))
            let id = try XCTUnwrap(chart.liveReview?.id)
            switch action {
            case 0: XCTAssertTrue(chart.cancelDrag())
            case 1: chart.activate(.init(tab: source.tab, symbol: symbol, period: source.period))
            case 2: api.next = liveSnapshot(pending: true, revision: "changed")
            case 3: api.next.accountSynced = false
            case 4: api.next.privateAt = Date().timeIntervalSince1970 - 17
            case 5: api.next.chartWritable = false
            case 6: api.next = liveSnapshot(pending: false)
            default: api.next.cooldownUntil = Date().timeIntervalSince1970 + 3600
            }
            await chart.refresh()
            XCTAssertNil(chart.liveReview)
            _ = await chart.confirmLive(id, in: source)
            XCTAssertTrue(api.liveCommands.isEmpty)
        }
    }

    @MainActor func testLivePositionStopAndTierRequireMatchingRevisionAndReadback() async throws {
        let api = ChartStub()
        let chart = PaperChartSession(api: api)
        let source = liveContext
        chart.activate(source)
        for (level, price) in [(PaperLevel.stop, Decimal(99)), (.target(0), Decimal(104))] {
            api.next = liveSnapshot(pending: false)
            await chart.refresh()
            let p = try XCTUnwrap(chart.position)
            let row = PaperChartLayout.Row(id: level, price: p.price(level), y: 10, rect: .zero, edge: "", detailed: false)
            var drag = PaperChartDrag(row: row, point: .zero, position: p)
            drag.preview = price
            let before = api.liveCommands.count
            try chart.stageLive(drag)
            let id = try XCTUnwrap(chart.liveReview?.id)
            let edit = try XCTUnwrap(PaperProtectionEdit(position: p, level: level, price: price))
            _ = await chart.apply(edit, level: level, in: source)
            XCTAssertTrue(api.changes.isEmpty)
            XCTAssertEqual(api.liveCommands.count, before)
            api.liveNext = liveSnapshot(pending: false, revision: "v2", stop: "99")
            let result = await chart.confirmLive(id, in: source)
            // The synthetic second response changes the revision but not the requested tier.
            XCTAssertEqual(result?.contains("已更新"), level == .stop)
            XCTAssertEqual(api.liveCommands.count, before + 1)
            let command = try XCTUnwrap(api.liveCommands.last)
            XCTAssertTrue(command.position)
            XCTAssertEqual(command.body.target, level == .stop ? "stop" : "tier")
            XCTAssertEqual(command.body.tierIndex, level == .stop ? nil : 0)
        }
    }
}

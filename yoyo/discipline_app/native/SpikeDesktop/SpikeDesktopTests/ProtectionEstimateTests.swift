import XCTest
@testable import SpikeDesktop

final class ProtectionEstimateTests: XCTestCase {
    typealias Order = DesktopOrder

    private let symbol = "BTC-USDT-SWAP"
    private let policy = Order.Policy(slippageRate: "0.001", feeRate: "0.0005", riskFraction: "0.05",
                                      takeProfits: [["3", "0.6"], ["5", "0.4"]])

    private func market(step: String = ".001", positions: [Order.Position] = [],
                        legacy: Bool = false, age: Double = 0) throws -> Order.Market {
        let limits = Order.Limits(supported: true, reason: nil, balanceBasis: "cashBal", balance: "2000",
            symbol: symbol, symbolUsedNotional: "0", accountUsedNotional: "0", symbolCapMultiple: "10",
            accountCapMultiple: "37", feeAdjustedRoom: "19900.49", collateralNotional: "166666")
        let snapshot = Order.Snapshot(mode: "paper", accountId: Order.Account.paper.id, policyRevision: 1,
            serverTime: 100, privateError: nil, entryLimits: limits, positions: positions,
            quotes: [symbol: .init(bid: "100", ask: "100", last: "100", time: 100 - age)],
            instruments: [symbol: .init(tick: ".01", tradable: true, step: step, minimum: step)],
            policy: legacy ? .init(slippageRate: "0.001") : policy, equity: "2000")
        return try Order.Market(snapshot, account: snapshot.accountId, symbol: symbol)
    }

    private func decimal(_ raw: String) -> Decimal {
        Decimal(string: raw, locale: Locale(identifier: "en_US_POSIX"))!
    }

    // Same limit orders as the Python paper preview regression.
    func testDraftMatchesRiskLimitedPreviewInBothDirections() throws {
        let state = try market()
        let long = Order.Draft(kind: "limit", price: "99", multiple: "10", stop: "97", targets: ["103", "108"])
        let buy = try XCTUnwrap(ProtectionEstimate.draft(long, market: state, automatic: nil))
        XCTAssertEqual(buy.stop?.quantity, decimal("45.495"))
        XCTAssertEqual(buy.stop?.amount, decimal("-99.8593184925"))
        XCTAssertEqual(buy.targets[0]?.quantity, decimal("27.297"))
        XCTAssertEqual(buy.targets[0]?.amount, decimal("103.6208177955"))
        XCTAssertEqual(buy.targets[1]?.amount, decimal("159.9341056920"))
        XCTAssertEqual(buy.total, decimal("263.5549234875"))
        XCTAssertEqual(Order.format(try XCTUnwrap(buy.ratio), digits: 2), "2.64")

        let short = Order.Draft(side: "short", kind: "limit", price: "101", multiple: "10",
                                stop: "103", targets: ["97", "92"])
        let sell = try XCTUnwrap(ProtectionEstimate.draft(short, market: state, automatic: nil))
        XCTAssertEqual(sell.stop?.quantity, decimal("45.413"))
        XCTAssertEqual(sell.stop?.amount, decimal("-100.1380037695"))
        XCTAssertEqual(sell.targets[0]?.quantity, decimal("27.247"))
        XCTAssertEqual(sell.targets[0]?.amount, decimal("103.6462665205"))
        XCTAssertEqual(sell.targets[1]?.amount, decimal("160.0688733640"))
        XCTAssertEqual(sell.total, decimal("263.7151398845"))
        XCTAssertEqual(Order.format(try XCTUnwrap(sell.ratio), digits: 2), "2.63")
    }

    func testAutomaticTriggerTicksAndManualTargetOverride() throws {
        var draft = Order.Draft(multiple: "10", stop: "99")
        let state = try market()
        let auto = try XCTUnwrap(ProtectionEstimate.draft(draft, market: state, automatic: nil))
        XCTAssertEqual(auto.stop?.quantity, decimal("76.911"))
        XCTAssertEqual(auto.targets[0]?.price, decimal("104.11"))
        XCTAssertEqual(auto.targets[1]?.price, decimal("106.71"))
        draft.targets[0] = "103"
        let moved = try XCTUnwrap(ProtectionEstimate.draft(draft, market: state, automatic: nil))
        XCTAssertEqual(moved.targets[1], auto.targets[1])
        XCTAssertLessThan(try XCTUnwrap(moved.ratio), try XCTUnwrap(auto.ratio))
        draft.targets[1] = "102"
        XCTAssertNil(ProtectionEstimate.draft(draft, market: state, automatic: nil)?.total)
        draft.stop = ""
        let noStop = try XCTUnwrap(ProtectionEstimate.draft(draft, market: state, automatic: nil))
        XCTAssertNotNil(noStop.targets[0]?.amount)
        XCTAssertNil(noStop.targets[0]?.ratio)
        XCTAssertNil(noStop.ratio)
    }

    func testPreviewUsesApprovedSizeAndLastTargetReceivesLotRemainder() throws {
        let plan = Order.Plan(quantity: "1.03", notional: "103", margin: "1.03", risk: "5.356",
            entry: "100", stop: "95", leverage: 100, takeProfitPrices: ["115.71", "126.12"],
            addTo: nil, reservedNotional: nil, riskLimited: true)
        let estimate = try XCTUnwrap(ProtectionEstimate.reviewed(plan, market: market(step: ".01"), long: true))
        XCTAssertEqual(estimate.stop?.quantity, decimal("1.03"))
        XCTAssertEqual(estimate.stop?.amount, decimal("-5.348226075"))
        XCTAssertEqual(estimate.targets[0]?.quantity, decimal("0.61"))
        XCTAssertEqual(estimate.targets[1]?.quantity, decimal("0.42"))
        XCTAssertEqual(estimate.total, decimal("20.31673152675"))
        XCTAssertEqual(Order.format(try XCTUnwrap(estimate.ratio), digits: 3), "3.799")
    }

    func testPaperDragUsesUnclosedLotsAndPreservesOriginalProtection() throws {
        let position = Order.Position(id: "p", symbol: symbol, side: "long", stop: "95", entry: "100",
            remaining: ".42", takeProfitPrices: ["115.71", "126.12"], stages: [0],
            protectionRevision: "r", closeStep: ".01", quantity: "1.03", entryFee: ".0515", policy: policy)
        let snapshot = try market(step: ".01", positions: [position]).snapshot
        let paper = try XCTUnwrap(PaperChartPosition(snapshot, symbol: symbol))
        let start = try XCTUnwrap(paper.estimate())
        XCTAssertNil(start.targets[0])
        XCTAssertEqual(start.total, decimal("10.8699708852"))
        XCTAssertEqual(start.stop?.quantity, decimal(".42"))
        let moved = try XCTUnwrap(paper.estimate(moving: .target(1), price: 130))
        XCTAssertGreaterThan(try XCTUnwrap(moved.total), try XCTUnwrap(start.total))
        XCTAssertEqual(moved.stop, start.stop)
        XCTAssertEqual(paper.targets[1], decimal("126.12"))
        let locked = try XCTUnwrap(paper.estimate(moving: .stop, price: 101))
        XCTAssertGreaterThan(try XCTUnwrap(locked.stop?.amount), 0)
        XCTAssertNil(locked.ratio)
        XCTAssertNil(locked.targets[1]?.ratio)
        XCTAssertEqual(paper.stop, 95)
    }

    func testScaleInIncludesOnlyTheSurvivingEntryFees() throws {
        let parent = Order.Position(id: "base", symbol: symbol, side: "short", stop: "110", entry: "99",
                                    remaining: "1", quantity: "4", entryFee: ".198")
        var plan = Order.Plan(quantity: "1", notional: "101", margin: "1.01", risk: "12",
            entry: "101", stop: "110", leverage: 100, takeProfitPrices: ["90", "80"],
            addTo: "base", reservedNotional: nil, riskLimited: false)
        let state = try market(positions: [parent])
        XCTAssertNil(ProtectionEstimate.reviewed(plan, market: state, long: false))
        plan.parentSnapshot = parent
        let result = try XCTUnwrap(ProtectionEstimate.reviewed(plan, market: state, long: false))
        XCTAssertEqual(result.stop?.quantity, 2)
        XCTAssertEqual(result.stop?.amount, decimal("-20.43011"))
        XCTAssertNil(ProtectionEstimate.reviewed(plan, market: state, long: true))
    }

    func testInvalidOrMissingDataNeverInventsEstimates() throws {
        var draft = Order.Draft(stop: "99")
        XCTAssertNil(ProtectionEstimate.draft(draft, market: try market(legacy: true), automatic: nil))
        XCTAssertNil(ProtectionEstimate.draft(draft, market: try market(age: 15), automatic: nil))
        draft.stop = "101"
        XCTAssertNil(ProtectionEstimate.draft(draft, market: try market(), automatic: nil))
        draft.stop = "99"
        draft.multiple = "11"
        XCTAssertNil(ProtectionEstimate.draft(draft, market: try market(), automatic: nil))
    }
}

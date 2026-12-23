import XCTest
@testable import SpikeDesktop

private typealias Order = DesktopOrder
private let btc = "BTC-USDT-SWAP"
private let sol = "SOL-USDT-SWAP"

private func limits(_ symbol: String = btc, _ used: String = "2000", _ total: String = "8000", cash: String = "1000") -> Order.Limits {
    .init(supported: true, reason: nil, balanceBasis: "cashBal", balance: cash, symbol: symbol,
          symbolUsedNotional: used, accountUsedNotional: total,
          symbolCapMultiple: [btc, "ETH-USDT-SWAP"].contains(symbol) ? "10" : "5", accountCapMultiple: "37")
}

private final class OrderStub: DesktopOrderServing, DesktopPaperManaging {
    var includePaper = false
    var responseMode: String?
    var submissionAccounts: [String] = []
    var paperActions: [Order.PaperAction] = []

    func perform(_ action: Order.PaperAction) async throws -> Order.Receipt {
        paperActions.append(action)
        switch action {
        case let .close(close):
            return .init(id: action.id, status: close.remaining == 0 ? "closed" : "reduced",
                         mode: "paper", message: nil, quantity: close.body.quantity,
                         remaining: close.remaining.description)
        case .cancel: return .init(id: action.id, status: "cancelled", mode: "paper", message: nil)
        }
    }

    var capabilities: Order.Limits? = limits()
    var cooldownUntil: Double?
    var responseAccount: String?
    var position: Order.Position?
    var statusValue = "processing"
    var protection: String?
    var lost = false
    var submissions: [Order.Entry] = []
    var lookups: [Bool] = []
    var holdPreview = false
    var planValue = "990"
    var autoStopPrice = "99"
    var autoStopPlan: Order.Plan?
    var suggestions = 0
    var previewed: [Order.Ticket] = []
    var previewEntries = [String]()

    func accounts() async throws -> Order.Accounts {
        .init(items: (includePaper ? [.paper] : []) + [.init(id: "primary", name: "A", environment: "okx_live"),
                      .init(id: "other", name: "B", environment: "okx_live")], defaultAccountId: includePaper ? Order.Account.paper.id : "primary")
    }

    func snapshot(account: String, symbol: String) async throws -> Order.Snapshot {
        .init(mode: responseMode ?? Order.Account.mode(for: account), accountId: responseAccount ?? account, policyRevision: 4, serverTime: 80,
              privateError: nil, entryLimits: capabilities, positions: position.map { [$0] } ?? [],
              quotes: [symbol: .init(bid: "100", ask: "100.05", last: "100", time: 79)],
              instruments: [symbol: .init(tick: "0.05", tradable: true, step: "0.001", minimum: "0.001")],
              policy: .init(slippageRate: "0.001", feeRate: "0.0005", riskFraction: "0.05",
                            takeProfits: [["3", "0.6"], ["5", "0.4"]]), equity: "1000", cooldownUntil: cooldownUntil)
    }

    func autoStop(account: String, ticket: Order.Ticket) async throws -> Order.AutoStop {
        suggestions += 1
        return .init(stop: autoStopPrice, plan: autoStopPlan)
    }

    func preview(account: String, ticket: Order.Ticket) async throws -> Order.Preview {
        previewed.append(ticket)
        let entry = previewEntries.isEmpty ? "100" : previewEntries.removeFirst()
        while holdPreview { await Task.yield() }
        return .init(mode: responseMode ?? Order.Account.mode(for: account), previewId: "serverPreview", plan: .init(
            quantity: "9.9", notional: planValue, margin: "9.9", risk: "10", entry: entry, stop: ticket.stop,
            leverage: 100, takeProfitPrices: ["103", "105"], addTo: nil, reservedNotional: planValue,
            riskLimited: false), policyRevision: 4, entryLimits: limits())
    }

    func submit(account: String, entry: Order.Entry) async throws -> Order.Receipt {
        submissionAccounts.append(account)
        submissions.append(entry)
        if lost { throw URLError(.timedOut) }
        return .init(id: entry.requestId, status: "processing", mode: responseMode ?? Order.Account.mode(for: account), message: nil)
    }

    func status(account: String, id: String, fenceMissing: Bool) async throws -> Order.Receipt {
        lookups.append(fenceMissing)
        return .init(id: id, status: fenceMissing ? "cancelled" : statusValue,
                     mode: responseMode ?? Order.Account.mode(for: account), message: nil, protection: protection)
    }
}

final class DesktopOrderTests: XCTestCase {
    func testScaleInRiskAndLotSizeCanBindBeforeExposure() async throws {
        let stub = OrderStub()
        stub.position = .init(id: "held", symbol: btc, side: "long", stop: "98")
        var snapshot = try await stub.snapshot(account: Order.Account.paper.id, symbol: btc)
        func capacity(_ draft: Order.Draft = .init()) throws -> Order.ScaleInCapacity? {
            let market = try Order.Market(snapshot, account: Order.Account.paper.id, symbol: btc)
            return Order.ScaleInCapacity(market, draft: draft)
        }
        XCTAssertNil(try capacity())
        snapshot.scaleInRemainingBudget = "0.002"
        let blocked = try XCTUnwrap(capacity())
        XCTAssertTrue(blocked.blocked?.contains("最小加仓需") == true)
        XCTAssertEqual(blocked.maximumNotional, 0)
        snapshot.scaleInRemainingBudget = "1"
        let allowed = try XCTUnwrap(capacity(.init(kind: "limit", price: "99")))
        XCTAssertNil(allowed.blocked)
        XCTAssertEqual(allowed.maximumNotional, Decimal(string: "82.467"))
        XCTAssertEqual(allowed.notional(for: 1), Decimal(string: "0.99"))
        XCTAssertEqual(allowed.quantity(for: 1.09) * allowed.reserveUnit, 1)
        snapshot.scaleInRemainingBudget = nil
        XCTAssertNil(try capacity())
    }

    private func journal() -> DesktopOrderJournal {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        addTeardownBlock { try? FileManager.default.removeItem(at: dir) }
        return DesktopOrderJournal(url: dir.appendingPathComponent("pending.json"))
    }

    private func plan(stop: String, targets: [String] = ["103", "105"]) -> Order.Plan {
        .init(quantity: "1", notional: "100", margin: "10", risk: "2", entry: "100", stop: stop,
              leverage: 1, takeProfitPrices: targets, addTo: nil, reservedNotional: "100", riskLimited: false)
    }

    @MainActor private func session(_ api: OrderStub, _ memory: DesktopOrderJournal) async -> DesktopOrderSession {
        let s = DesktopOrderSession(symbol: btc, tabID: UUID(), api: api, journal: memory)
        await s.refresh()
        s.draft.stop = "99"
        return s
    }

    @MainActor func testPaperIsDefaultAndItsConfirmationCannotBeRoutedToLive() async throws {
        let api = OrderStub()
        api.includePaper = true
        let s = await session(api, journal())
        XCTAssertEqual(s.account, .paper)
        await s.calculate()
        let review = try XCTUnwrap(s.review)
        XCTAssertFalse(review.entry.confirmedLive)
        let wire = try XCTUnwrap(JSONSerialization.jsonObject(with: DesktopOrderService.encode(review.entry)) as? [String: Any])
        XCTAssertEqual(wire["confirmed_live"] as? Bool, false)
        s.select(s.accounts[1])
        XCTAssertNil(s.review)
        XCTAssertNil(s.market)
        XCTAssertTrue(s.draft.stop.isEmpty)
        await s.confirm(review)
        XCTAssertTrue(api.submissions.isEmpty)
        await s.refresh()
        s.draft.stop = "99"
        await s.calculate()
        let liveReview = try XCTUnwrap(s.review)
        XCTAssertTrue(liveReview.entry.confirmedLive)
        s.select(.paper)
        await s.confirm(liveReview)
        XCTAssertTrue(api.submissions.isEmpty)
        await s.refresh()
        s.draft.stop = "99"
        await s.calculate()
        await s.confirm(try XCTUnwrap(s.review))
        XCTAssertEqual(api.submissionAccounts, [Order.Account.paper.id])
        XCTAssertFalse(try XCTUnwrap(api.submissions.first).confirmedLive)
    }

    @MainActor func testMismatchedEnvironmentFailsAndPendingPaperRecoveryStaysPaper() async throws {
        let api = OrderStub()
        api.includePaper = true
        let memory = journal()
        let s = await session(api, memory)
        api.responseMode = "okx_live"
        await s.calculate()
        XCTAssertNil(s.review)
        await s.refresh()
        XCTAssertNil(s.market)
        api.responseMode = nil
        await s.refresh()
        s.draft.stop = "99"
        await s.calculate()
        api.lost = true
        await s.confirm(try XCTUnwrap(s.review))
        api.statusValue = "filled"
        api.responseMode = "okx_live"
        let recovered = DesktopOrderSession(symbol: btc, tabID: UUID(), api: api, journal: memory, preferredAccount: "primary")
        await recovered.refresh()
        XCTAssertEqual(recovered.account, .paper)
        XCTAssertNotNil(try memory.pending())
        XCTAssertNil(recovered.receipt)
        api.responseMode = nil
        await recovered.refresh()
        XCTAssertNil(try memory.pending())
        XCTAssertEqual(recovered.receipt?.mode, "paper")
        XCTAssertEqual(api.submissions.count, 1)
    }

    @MainActor func testPaperManagementRequiresSelectedPaperAndMatchingPosition() async throws {
        let api = OrderStub()
        api.includePaper = true
        let pos = Order.Position(id: "existing", symbol: btc, side: "long", stop: "99", remaining: "8",
                                 protectionRevision: "abc", closeStep: ".01", closeMinimum: ".01")
        let size = try XCTUnwrap(PaperCloseSize(pos))
        let close = try XCTUnwrap(PaperClose(size, quantity: 2))
        let s = await session(api, journal())
        await s.managePaper(.close(close))
        XCTAssertTrue(api.paperActions.isEmpty)
        api.position = pos
        await s.refresh()
        let reduced = await s.managePaper(.close(close))
        XCTAssertTrue(reduced)
        XCTAssertEqual(api.paperActions, [.close(close)])
        api.position?.remaining = "6"
        api.position?.protectionRevision = "new"
        await s.refresh()
        await s.managePaper(.close(close))
        XCTAssertEqual(api.paperActions.count, 1)
        api.position = pos
        s.select(s.accounts[1])
        await s.refresh()
        await s.managePaper(.close(close))
        XCTAssertEqual(api.paperActions.count, 1)
    }

    func testBalanceLimitsAreGrossAndPerSymbol() throws {
        for (symbol, cap) in [(btc, 10), ("ETH-USDT-SWAP", 10), (sol, 5), ("WBTC-USDT-SWAP", 5)] {
            let budget = try Order.Budget(limits(symbol, "0", "0"), symbol: symbol)
            XCTAssertNil(budget.issue(Decimal(cap)))
            XCTAssertNotNil(budget.issue(Decimal(cap) + Decimal(string: "0.000001")!))
        }
        let nearlyFull = try Order.Budget(limits(sol, "1100", "36999.99"), symbol: sol)
        XCTAssertEqual(nearlyFull.room, Decimal(string: "0.01"))
        XCTAssertNil(nearlyFull.issue(Decimal(string: "0.00001")!))
        XCTAssertNotNil(nearlyFull.issue(Decimal(string: "0.000011")!))
        XCTAssertEqual(try Order.Budget(limits(sol, "100", "38000"), symbol: sol).maximum, 0)
        XCTAssertEqual(try Order.Budget(limits(btc, "3250", "4000"), symbol: btc).maximum, Decimal(string: "6.75"))
        XCTAssertThrowsError(try Order.Budget(limits(btc), symbol: sol))
        XCTAssertThrowsError(try Order.Budget(limits(btc, "200", "100"), symbol: btc))
        XCTAssertThrowsError(try Order.Budget(nil, symbol: btc))
    }

    func testChartLimitPriceRoundsOnDecimalAndNonDecimalTicks() {
        let nickel = Decimal(string: "0.05")!
        let eighth = Decimal(string: "0.125")!
        XCTAssertEqual(Order.chartLimitPrice(100.074, tick: nickel), "100.05")
        XCTAssertEqual(Order.chartLimitPrice(100.075, tick: nickel), "100.1")
        XCTAssertEqual(Order.chartLimitPrice(100.07, tick: eighth), "100.125")
        XCTAssertEqual(Order.chartLimitPrice(1234.5, tick: Decimal(string: "0.25")!), "1234.5")
        XCTAssertEqual(Order.chartLimitPrice(1e-20, tick: Decimal(string: "1e-20")!), "0.00000000000000000001")
        XCTAssertNil(Order.chartLimitPrice(0, tick: nickel))
        XCTAssertNil(Order.chartLimitPrice(-1, tick: nickel))
        XCTAssertNil(Order.chartLimitPrice(.nan, tick: nickel))
        XCTAssertNil(Order.chartLimitPrice(.infinity, tick: nickel))
        XCTAssertNil(Order.chartLimitPrice(100, tick: 0))
        XCTAssertNil(Order.chartLimitPrice(100, tick: -nickel))
        XCTAssertNil(Order.chartLimitPrice(100, tick: .nan))
    }

    @MainActor func testChartLimitCanStageBeforeFirstRefreshAndAppliesAfterPositionInitialization() async throws {
        let api = OrderStub()
        let s = DesktopOrderSession(symbol: btc, tabID: UUID(), api: api, journal: journal())
        s.selectedSection = .positions
        XCTAssertTrue(s.stageChartLimit(price: 100.07, side: "long"))
        let stagedID = try XCTUnwrap(s.chartLimitID)
        XCTAssertEqual(s.draft.kind, "market")
        XCTAssertEqual(s.draft.price, "")
        XCTAssertEqual(s.selectedSection, .positions)

        await s.refresh()
        XCTAssertEqual(s.chartLimitID, stagedID)
        XCTAssertEqual(s.draft.side, "long")
        XCTAssertEqual(s.draft.kind, "limit")
        XCTAssertEqual(s.draft.price, "100.05")
        XCTAssertEqual(s.selectedSection, .entry)

        XCTAssertTrue(s.stageChartLimit(price: 101.02, side: "short"))
        XCTAssertEqual(s.draft.side, "short")
        XCTAssertEqual(s.draft.price, "101")
        XCTAssertNotEqual(s.chartLimitID, stagedID)
    }

    @MainActor func testChartLimitOnExistingPositionAllowsOnlyMatchingDirection() async throws {
        let api = OrderStub()
        api.position = .init(id: "existing", symbol: btc, side: "long", stop: "99")
        let s = await session(api, journal())
        XCTAssertTrue(s.stageChartLimit(price: 100.07, side: "long"))
        let id = try XCTUnwrap(s.chartLimitID)
        XCTAssertEqual(s.draft.side, "long")
        XCTAssertEqual(s.draft.stop, "99")

        XCTAssertFalse(s.stageChartLimit(price: 101, side: "short"))
        XCTAssertEqual(s.draft.side, "long")
        XCTAssertEqual(s.draft.price, "100.05")
        XCTAssertEqual(s.chartLimitID, id)
        XCTAssertNotNil(s.issue)
        s.changeSide("short")
        XCTAssertEqual(s.draft.side, "long")
    }

    @MainActor func testChangeSideKeepsSizingAndLimitButClearsOldProtection() async {
        let s = await session(OrderStub(), journal())
        s.draft.kind = "limit"
        s.draft.price = "100.05"
        s.draft.multiple = "2.5"
        s.draft.stop = "99"
        s.draft.targets = ["102", "104"]

        s.changeSide("short")
        XCTAssertEqual(s.draft.side, "short")
        XCTAssertEqual(s.draft.kind, "limit")
        XCTAssertEqual(s.draft.price, "100.05")
        XCTAssertEqual(s.draft.multiple, "2.5")
        XCTAssertEqual(s.draft.stop, "")
        XCTAssertEqual(s.draft.targets, ["", ""])

        s.draft.stop = "101"
        s.draft.targets = ["99", "98"]
        s.changeSide("short")
        XCTAssertEqual(s.draft.stop, "101")
        XCTAssertEqual(s.draft.targets, ["99", "98"])
    }

    @MainActor func testAccountChangeDropsUnusedStagedChartLimit() async throws {
        let s = await session(OrderStub(), journal())
        s.selectedSection = .positions
        s.select(s.accounts[1])
        XCTAssertNil(s.market)
        XCTAssertTrue(s.stageChartLimit(price: 100.07, side: "long"))
        XCTAssertNotNil(s.chartLimitID)
        s.select(s.accounts[0])
        XCTAssertNil(s.chartLimitID)
        XCTAssertEqual(s.selectedSection, .entry)

        await s.refresh()
        XCTAssertEqual(s.draft.kind, "market")
        XCTAssertEqual(s.draft.price, "")
        XCTAssertNil(s.chartLimitID)
    }

    @MainActor func testJournalRecoveryCannotApplyAStagedChartLimit() async throws {
        let memory = journal()
        try memory.save(.init(id: String(repeating: "a", count: 32), account: "primary", symbol: btc, side: "long"))
        let s = DesktopOrderSession(symbol: btc, tabID: UUID(), api: OrderStub(), journal: memory)
        XCTAssertTrue(s.stageChartLimit(price: 100.07, side: "long"))
        await s.refresh()
        XCTAssertNotNil(s.intent)
        XCTAssertNil(s.market)
        XCTAssertNil(s.chartLimitID)
        XCTAssertEqual(s.draft.kind, "market")
        XCTAssertEqual(s.draft.price, "")
        XCTAssertFalse(s.stageChartLimit(price: 101, side: "long"))
        s.changeSide("short")
        XCTAssertEqual(s.draft.side, "long")
    }

    func testSuggestedStopRoundsOutwardAndNeverNarrowsWiderOneR() throws {
        for long in [true, false] {
            let tick = Decimal(string: "0.05")!
            let entry = Decimal(string: "100.05")!
            let stop = try Order.suggestedStop(oneR: long ? 99 : 101, entry: entry, long: long, tick: tick)
            XCTAssertEqual(stop.description, long ? "98" : "102.1")
            XCTAssertGreaterThanOrEqual(abs(stop - entry) * 100, entry * 2)
            let wider: Decimal = long ? 96 : 104
            XCTAssertEqual(try Order.suggestedStop(oneR: wider, entry: entry, long: long, tick: tick), wider)
            XCTAssertThrowsError(try Order.suggestedStop(oneR: entry, entry: entry, long: long, tick: tick))
        }
    }

    @MainActor func testBlankStopPreviewsProtectedTicketAndPreservesManualTargets() async throws {
        for paper in [false, true] {
            let api = OrderStub()
            api.includePaper = paper
            api.autoStopPlan = plan(stop: "99")
            let s = await session(api, journal())
            s.draft.stop = ""
            s.draft.targets = ["108", ""]
            XCTAssertThrowsError(try s.draft.ticket(XCTUnwrap(s.market)))
            await s.calculate()
            let review = try XCTUnwrap(s.review)
            XCTAssertEqual(review.ticket.stop, "98")
            XCTAssertEqual(review.ticket.takeProfits, ["108", nil])
            XCTAssertEqual(api.previewed, [review.ticket])
            XCTAssertTrue(s.calculatedStop)
            XCTAssertTrue(api.submissions.isEmpty)
            s.edit()
            s.draft.stop = "99.5"
            await s.calculate()
            XCTAssertEqual(s.review?.ticket.stop, "99.5")
            XCTAssertEqual(api.suggestions, 1)
        }
    }

    @MainActor func testStopFloorRepricesOnceAndRejectsRepeatedAdverseDrift() async {
        let api = OrderStub()
        let s = await session(api, journal())
        api.autoStopPlan = plan(stop: "99")
        s.draft.stop = ""
        api.previewEntries = ["99", "99"]
        await s.calculate()
        XCTAssertEqual(api.previewed.map(\.stop), ["98", "97"])
        XCTAssertEqual(s.review?.ticket.stop, "97")
        s.clearDraft()
        api.previewEntries = ["99", "98"]
        await s.calculate()
        XCTAssertNil(s.review)
        XCTAssertNotNil(s.issue)
        XCTAssertTrue(api.submissions.isEmpty)
    }

    @MainActor func testLimitShortUsesItsOwnEntryAndDiscardsTightPlan() async {
        let api = OrderStub()
        let s = await session(api, journal())
        XCTAssertTrue(s.stageChartLimit(price: 100, side: "short"))
        api.autoStopPrice = "101"
        api.autoStopPlan = plan(stop: "101")
        await s.calculate(automaticStop: true)
        XCTAssertEqual(s.draft.stop, "102")
        XCTAssertNil(s.automaticPlan)
        XCTAssertEqual(s.chartFitPrices.count, 4)
        XCTAssertTrue(s.chartFitPrices.contains(102))
        XCTAssertLessThan(s.chartFitPrices.min() ?? 100, 90)
        s.selectedSection = .positions
        XCTAssertTrue(s.chartFitPrices.isEmpty)
        s.selectedSection = .entry
        XCTAssertTrue(api.previewed.isEmpty)
        await s.calculate()
        XCTAssertEqual(s.review?.ticket.side, "short")
        XCTAssertEqual(s.review?.ticket.stop, "102")
        XCTAssertTrue(api.submissions.isEmpty)
    }

    @MainActor func testLeavingEntryAndClearingCannotRecreateDraftOrTouchBook() async {
        let api = OrderStub()
        api.includePaper = true
        let s = await session(api, journal())
        XCTAssertTrue(s.stageChartLimit(price: 100, side: "long"))
        XCTAssertTrue(s.showsChartDraft)
        s.chartDrag = .init(original: .init(id: .stop, price: 99, long: true), start: .zero, period: .m15, tick: 1)
        for section in [PaperBookSection.positions, .orders, .history] {
            s.selectedSection = section
            XCTAssertFalse(s.showsChartDraft)
            XCTAssertNil(s.chartDrag)
        }
        s.selectedSection = .entry
        await s.calculate()
        XCTAssertNotNil(s.review)
        s.clearDraft()
        await s.refresh()
        XCTAssertNil(s.review)
        XCTAssertNil(s.chartLimitID)
        XCTAssertEqual(s.draft, .init())
        XCTAssertFalse(s.showsChartDraft)
        XCTAssertTrue(s.chartFitPrices.isEmpty)
        XCTAssertTrue(s.stageChartLimit(price: 98, side: "long"))
        XCTAssertTrue(s.showsChartDraft)
        XCTAssertTrue(api.submissions.isEmpty && api.paperActions.isEmpty)
        api.position = .init(id: "old", symbol: btc, side: "short", stop: "101")
        await s.refresh()
        s.clearDraft()
        XCTAssertEqual(s.draft.stop, "101")
        XCTAssertEqual(s.draft.side, "short")
        XCTAssertFalse(s.draft.needsStopSuggestion(s.market!))
    }

    @MainActor func testClearDoesNotDiscardSubmittedIntentOrReapplyDeferredChartPrice() async throws {
        let api = OrderStub()
        let memory = journal()
        let s = DesktopOrderSession(symbol: btc, tabID: UUID(), api: api, journal: memory)
        XCTAssertTrue(s.stageChartLimit(price: 95, side: "long"))
        s.clearDraft()
        await s.refresh()
        XCTAssertEqual(s.draft, .init())
        XCTAssertFalse(s.showsChartDraft)
        await s.calculate()
        let review = try XCTUnwrap(s.review)
        await s.confirm(review)
        s.clearDraft()
        XCTAssertEqual(s.intent?.id, review.id)
        XCTAssertEqual(try memory.pending()?.id, review.id)
        XCTAssertEqual(api.submissions.count, 1)
    }

    @MainActor func testAutomaticPlanIsStoredOnlyForMatchingStopAndClearsWithOrderInputs() async {
        let api = OrderStub()
        api.autoStopPrice = "97"
        api.autoStopPlan = plan(stop: "97", targets: ["103", "105"])
        let s = await session(api, journal())
        await s.calculate(automaticStop: true)
        XCTAssertEqual(s.automaticPlan?.stop, "97")
        XCTAssertEqual(s.draft.stop, "97")

        s.draft.targets = ["104", "106"]
        XCTAssertEqual(s.automaticPlan?.takeProfitPrices, ["103", "105"])

        api.autoStopPrice = "96.5"
        api.autoStopPlan = plan(stop: "96.5", targets: ["102", "104"])
        await s.calculate(automaticStop: true)
        XCTAssertEqual(s.automaticPlan?.stop, "96.5")
        XCTAssertEqual(s.draft.stop, "96.5")

        s.draft.multiple = "2"
        XCTAssertNil(s.automaticPlan)

        api.autoStopPrice = "97"
        api.autoStopPlan = plan(stop: "96.5")
        await s.calculate(automaticStop: true)
        XCTAssertNil(s.automaticPlan)
    }

    @MainActor func testZeroCashStillShowsTheQuoteAndRecoversWithoutReopening() async throws {
        let api = OrderStub()
        api.capabilities = limits(btc, "0", "0", cash: "0")
        let s = await session(api, journal())
        let market = try XCTUnwrap(s.market)
        XCTAssertEqual(market.quote.ask, "100.05")
        XCTAssertEqual(market.budget.maximum, 0)
        XCTAssertNil(s.draft.estimatedQuantity(market))
        XCTAssertThrowsError(try s.draft.ticket(market))
        XCTAssertThrowsError(try s.draft.ticket(market, automaticStop: true))
        XCTAssertTrue(api.submissions.isEmpty)
        api.capabilities = limits(btc, "0", "0")
        await s.refresh()
        XCTAssertEqual(s.market?.budget.maximum, 10)
        XCTAssertNoThrow(try s.draft.ticket(XCTUnwrap(s.market)))
    }

    func testPayloadCarriesIncrementNotExchangeSetting() async throws {
        let state = try await OrderStub().snapshot(account: "primary", symbol: btc)
        let market = try Order.Market(state, account: "primary", symbol: btc)
        var d = Order.Draft()
        d.multiple = "2.50"
        d.stop = "99.95"
        d.targets = ["102", ""]
        let ticket = try d.ticket(market)
        let json = try XCTUnwrap(JSONSerialization.jsonObject(with: DesktopOrderService.encode(ticket)) as? [String: Any])
        XCTAssertEqual(json["balance_multiple"] as? String, "2.5")
        XCTAssertEqual(json["leverage"] as? Int, 1)
        XCTAssertEqual(json["client_surface"] as? String, "desktop")
        XCTAssertEqual(json["sizing_mode"] as? String, "exposure")
        XCTAssertEqual(json["fraction"] as? String, "1")
        XCTAssertTrue((json["take_profits"] as? [Any])?.last is NSNull)
        for invalid in ["", "0", "NaN", "-2", "1,234", "8.00000001", "1e4", "2..3", "2abc"] {
            d.multiple = invalid
            XCTAssertThrowsError(try d.ticket(market))
        }
        d.multiple = "1"
        d.stop = "99.98"
        XCTAssertThrowsError(try d.ticket(market))
        d.side = "short"
        d.stop = "98"
        XCTAssertThrowsError(try d.ticket(market))
        d.kind = "limit"
        d.price = "101"
        d.stop = "102"
        d.targets = ["", ""]
        XCTAssertEqual(try d.ticket(market).price, "101")
        d.price = "90"
        XCTAssertEqual(d.estimatedQuantity(market), 10)
    }

    @MainActor func testOldServiceMismatchedAccountAndOversizedPlanFailClosed() async throws {
        let api = OrderStub()
        api.capabilities = nil
        let s = await session(api, journal())
        XCTAssertNil(s.market)
        api.capabilities = limits()
        api.responseAccount = "other"
        await s.refresh()
        XCTAssertNil(s.market)
        api.responseAccount = nil
        await s.refresh()
        api.planValue = "1000.00001"
        await s.calculate()
        XCTAssertNil(s.review)
        XCTAssertTrue(api.submissions.isEmpty)
    }

    @MainActor func testAccountChangeAndParentChangeClearDraft() async throws {
        let api = OrderStub()
        let s = await session(api, journal())
        await s.calculate()
        XCTAssertNotNil(s.review)
        s.select(s.accounts[1])
        XCTAssertNil(s.review)
        XCTAssertNil(s.market)
        XCTAssertEqual(s.draft.stop, "")
        api.position = .init(id: "existing", symbol: btc, side: "short", stop: "101")
        await s.refresh()
        let ticket = try s.draft.ticket(XCTUnwrap(s.market))
        XCTAssertEqual(ticket.side, "short")
        XCTAssertEqual(ticket.stop, "101")
        api.position = nil
        await s.refresh()
        XCTAssertEqual(s.draft.stop, "")
    }

    @MainActor func testEditDuringPreviewAndExpiredReviewDoNotSubmit() async throws {
        let api = OrderStub()
        let s = await session(api, journal())
        api.holdPreview = true
        let task = Task { await s.calculate() }
        while !s.busy { await Task.yield() }
        s.draft.multiple = "2"
        api.holdPreview = false
        await task.value
        XCTAssertNil(s.review)
        await s.calculate()
        let review = try XCTUnwrap(s.review)
        await s.confirm(review, now: review.expires)
        XCTAssertNil(s.review)
        XCTAssertTrue(api.submissions.isEmpty)
    }

    @MainActor func testLostResponseRestartAndDoubleClickNeverResend() async throws {
        let api = OrderStub()
        api.lost = true
        let memory = journal()
        let s = await session(api, memory)
        await s.calculate(automaticStop: true)
        XCTAssertEqual(s.draft.stop, "98")
        XCTAssertTrue(api.submissions.isEmpty)
        await s.calculate()
        let review = try XCTUnwrap(s.review)
        await s.confirm(review)
        await s.confirm(review)
        XCTAssertEqual(api.submissions.map(\.requestId), [review.id])
        XCTAssertEqual(api.submissions.first?.previewId, "serverPreview")
        XCTAssertEqual(try memory.pending()?.id, review.id)
        let reopened = await session(api, memory)
        XCTAssertEqual(reopened.intent?.id, review.id)
        XCTAssertNil(reopened.market)
        api.statusValue = "filled"
        await reopened.refresh()
        XCTAssertTrue(try XCTUnwrap(reopened.receipt).needsProtectionCheck)
        XCTAssertFalse(reopened.returnAfterSuccess(review.id))
        XCTAssertEqual(try memory.pending()?.id, review.id)
        api.protection = "emergency-submitted"
        await reopened.refresh()
        XCTAssertFalse(try XCTUnwrap(reopened.receipt).resolved)
        XCTAssertEqual(try memory.pending()?.id, review.id)
        api.protection = "exchange-verified"
        await reopened.refresh()
        XCTAssertTrue(try XCTUnwrap(reopened.receipt).resolved)
        XCTAssertNil(try memory.pending())
        XCTAssertTrue(reopened.returnAfterSuccess(review.id))
        XCTAssertEqual(reopened.selectedSection, .entry)
        XCTAssertEqual(api.submissions.count, 1)
    }

    @MainActor func testPristineMarketIsSilentAndOrdinaryReceiptsReturnOnlyOnce() async throws {
        for status in ["filled", "pending"] {
            let api = OrderStub()
            api.includePaper = true
            api.statusValue = status
            let s = DesktopOrderSession(symbol: btc, tabID: UUID(), api: api, journal: journal())
            await s.refresh()
            XCTAssertFalse(s.showsChartDraft)
            XCTAssertTrue(s.chartFitPrices.isEmpty)
            s.marketHandlesRequested = true
            XCTAssertTrue(s.showsChartDraft)
            s.clearDraft()
            XCTAssertFalse(s.showsChartDraft)
            if status == "pending" { XCTAssertTrue(s.stageChartLimit(price: 100, side: "long")) }
            await s.calculate()
            let review = try XCTUnwrap(s.review, s.issue ?? status)
            await s.confirm(review)
            XCTAssertFalse(s.returnAfterSuccess(review.id))
            await s.refresh()
            XCTAssertFalse(s.returnAfterSuccess("other"))
            XCTAssertTrue(s.returnAfterSuccess(review.id))
            XCTAssertFalse(s.returnAfterSuccess(review.id))
            XCTAssertEqual(s.selectedSection, status == "filled" ? .positions : .orders)
            XCTAssertNil(s.intent)
            XCTAssertNil(s.receipt)
            await s.refresh()
            s.selectedSection = .entry
            XCTAssertFalse(s.showsChartDraft)
            XCTAssertEqual(api.submissions.count, 1)
        }
    }

    @MainActor func testCooldownInvalidatesReviewAndBlocksOnlyEntry() async throws {
        for paper in [true, false] {
            let api = OrderStub()
            api.includePaper = paper
            let order = await session(api, journal())
            await order.calculate()
            let prior = try XCTUnwrap(order.review)
            api.cooldownUntil = 80 + 86400
            await order.refresh()
            let market = try XCTUnwrap(order.market)
            XCTAssertNil(order.review)
            XCTAssertEqual(market.cooldownText(at: market.receivedAt), "24:00:00")
            XCTAssertEqual(market.cooldownText(at: market.receivedAt.addingTimeInterval(86399)), "00:00:01")
            XCTAssertEqual(market.cooldownText(at: market.receivedAt.addingTimeInterval(86400)), "正在核对")
            XCTAssertFalse(order.stageChartLimit(price: 98, side: "long"))
            XCTAssertFalse(order.showsChartDraft)
            await order.calculate()
            await order.confirm(prior)
            XCTAssertTrue(api.submissions.isEmpty)
            XCTAssertEqual(api.previewed.count, 1)
            api.cooldownUntil = 80
            await order.refresh()
            XCTAssertFalse(try XCTUnwrap(order.market).snapshot.coolingDown)
            await order.calculate()
            XCTAssertNotNil(order.review)
        }
    }

    func testAccountMultipleUsesCashAndExistingExposureOnly() throws {
        let active = try Order.Budget(limits(btc, "2342", "4563"), symbol: btc)
        XCTAssertEqual(active.currentMultiple, Decimal(string: "4.563"))
        XCTAssertNil(try Order.Budget(limits(cash: "0"), symbol: btc).currentMultiple)
    }

    func testMissingLiveTargetDoesNotHideProtectionStatusOrShiftStages() throws {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        let data = Data(#"""
        {"mode":"okx_live","account_id":"primary","policy_revision":1,"server_time":100,
         "account_synced":true,"private_at":99,"quotes":{},"instruments":{},
         "positions":[{"id":"a","symbol":"BTC-USDT-SWAP","side":"long","stop":"90",
           "protection":"exchange-verified","protection_editable":true,"take_profit_prices":[null,"120"]}]}
        """#.utf8)
        var state = try decoder.decode(Order.Snapshot.self, from: data)
        var row = try XCTUnwrap(state.positions.first)
        XCTAssertEqual(row.takeProfitPrices, [nil, "120"])
        XCTAssertEqual(row.openTargets.map { $0.index }, [1])
        XCTAssertFalse(state.hasVerifiedProtection(row))
        row.takeProfitPrices = ["110", "120"]
        XCTAssertTrue(state.hasVerifiedProtection(row))
        state.accountSynced = false
        XCTAssertFalse(state.hasVerifiedProtection(row))
        state.accountSynced = true
        state.privateAt = 84
        XCTAssertFalse(state.hasVerifiedProtection(row))
    }

    func testPartialCancellationAndWarningReceiptsStayVisible() throws {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        let data = Data(#"{"id":"id","mode":"okx_live","status":"partial_cancelled","partial_cancelled":true,"filled_notional":"400","protection":"awaiting-exchange"}"#.utf8)
        var r = try decoder.decode(Order.Receipt.self, from: data)
        XCTAssertTrue(r.needsProtectionCheck)
        XCTAssertEqual(r.filledNotional, "400")
        XCTAssertEqual(r.title, "部分成交，余单已撤")
        XCTAssertFalse(r.resolved)
        XCTAssertNil(r.automaticReturnID)
        r.protection = "exchange-verified"
        XCTAssertTrue(r.resolved)
        XCTAssertNil(r.automaticReturnID)
        for status in ["partially_filled", "cancelled", "rejected", "interrupted", "processing"] {
            XCTAssertNil(Order.Receipt(id: "id", status: status, mode: "paper", message: nil).automaticReturnID)
        }
    }

    @MainActor func testOnlyFenceAfterSixAbsentReads() async throws {
        let api = OrderStub()
        api.statusValue = "not_found"
        let s = await session(api, journal())
        await s.calculate()
        let review = try XCTUnwrap(s.review)
        await s.confirm(review)
        for _ in 0..<7 { await s.refresh() }
        XCTAssertEqual(api.lookups, Array(repeating: false, count: 6) + [true])
        XCTAssertEqual(s.receipt?.status, "cancelled")
        XCTAssertEqual(api.submissions.count, 1)
    }

    @MainActor func testChangingSizeClearsAnAutomaticStopButPreservesAManualPrice() async {
        let s = await session(OrderStub(), journal())
        await s.calculate(automaticStop: true)
        s.draft.multiple = "2"
        XCTAssertEqual(s.draft.stop, "")
        s.draft.stop = "98.5"
        s.draft.multiple = "3"
        XCTAssertEqual(s.draft.stop, "98.5")
    }

    @MainActor func testASecondPanelCannotOverwriteAnOutstandingRequest() async throws {
        let api = OrderStub()
        let memory = journal()
        let one = await session(api, memory)
        let two = await session(api, memory)
        await one.calculate()
        await two.calculate()
        let first = try XCTUnwrap(one.review)
        let second = try XCTUnwrap(two.review)
        await one.confirm(first)
        await two.confirm(second)
        XCTAssertEqual(api.submissions.map(\.requestId), [first.id])
        XCTAssertEqual(try memory.pending()?.id, first.id)
        XCTAssertNotNil(two.issue)
    }

    @MainActor func testReplayAndHistoryDoNotOpenTicket() {
        let store = WorkspaceStore()
        store.workspacePersistenceReady = false
        store.activeTab.barReplayActive = true
        store.toggleOrderPanel()
        XCTAssertNil(store.orderSession)
        store.activeTab.barReplayActive = false
        store.activeTab.controller.centerHistory(target: 10, open: 10, window: nil, bars: [], period: .h1)
        store.activeTab.controller.prepareForPeriodChange(bars: [], period: .h1)
        store.toggleOrderPanel()
        XCTAssertNil(store.orderSession)
        store.activeTab.controller.resetToLatest()
        store.toggleOrderPanel()
        XCTAssertEqual(store.orderSession?.symbol, store.activeTab.symbol)
    }
}

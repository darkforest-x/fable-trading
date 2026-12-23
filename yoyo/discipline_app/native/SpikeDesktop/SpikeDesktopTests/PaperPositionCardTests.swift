import XCTest
@testable import SpikeDesktop

final class PaperPositionCardTests: XCTestCase {
    private let symbol = "XLM-USDT-SWAP"

    private func snapshot(short: Bool = true, partial: Bool = false, mode: String = "paper",
                          otherPositions: [DesktopOrder.Position] = []) -> DesktopOrder.Snapshot {
        let pos = DesktopOrder.Position(id: "x", symbol: symbol, side: short ? "short" : "long",
            stop: short ? "0.121" : "0.119", entry: "0.12", remaining: partial ? "4000" : "10000",
            takeProfitPrices: short ? ["0.118", "0.116"] : ["0.122", "0.124"],
            stages: partial ? [0] : [], protectionRevision: "revision")
        let limits = DesktopOrder.Limits(supported: true, reason: nil, balanceBasis: "cashBal", balance: "2000",
            symbol: symbol, symbolUsedNotional: "1800", accountUsedNotional: "2500",
            symbolCapMultiple: "5", accountCapMultiple: "37")
        return .init(mode: mode, accountId: mode == "paper" ? "desktop-paper" : "live", policyRevision: 1, serverTime: 80,
                     privateError: nil, entryLimits: limits, positions: otherPositions + [pos],
                     quotes: [symbol: .init(bid: "0.1205", ask: "0.12051", last: "0.1205", time: 79)],
                     instruments: [symbol: .init(tick: "0.00001", tradable: true)])
    }

    func testSignedPnlAndExposureUsePositionOnlyWithoutPendingOrders() throws {
        for short in [true, false] {
            let state = snapshot(short: short)
            let p = try XCTUnwrap(PaperChartPosition(state, symbol: symbol))
            let values = try XCTUnwrap(PaperPositionValues(row: state.positions[0], position: p, cash: 2000, latest: nil))
            XCTAssertEqual(values.pnl, short ? -5 : 5)
            XCTAssertEqual(values.notional, 1205)
            XCTAssertEqual(values.exposure, Decimal(string: "0.6025"))
            XCTAssertEqual(values.balanceReturn, short ? -0.25 : 0.25)
        }
    }

    func testPartialFillKeepsOriginalTargetIndexAndUsesRemainingAtChartPrice() throws {
        let state = snapshot(partial: true)
        let row = state.positions[0]
        let p = try XCTUnwrap(PaperChartPosition(state, symbol: symbol))
        let values = try XCTUnwrap(PaperPositionValues(row: row, position: p, cash: 2000, latest: Decimal(string: "0.117")))
        XCTAssertEqual(values.pnl, 12)
        XCTAssertEqual(values.notional, 468)
        XCTAssertEqual(row.openTargets.map(\.index), [1])
        XCTAssertEqual(row.openTargets.map(\.price), ["0.116"])
        XCTAssertNotNil(p.inputIssue(.target(0), text: "0.119"))
        XCTAssertNil(p.inputIssue(.target(1), text: "0.115"))
    }

    func testNeverCombineContractsReopenedPositionsOrRevisions() throws {
        let state = snapshot()
        let row = state.positions[0]
        let p = try XCTUnwrap(PaperChartPosition(state, symbol: symbol))
        for mismatch in [
            DesktopOrder.Position(id: "y", symbol: symbol, side: row.side, stop: row.stop,
                                  entry: row.entry, remaining: row.remaining, protectionRevision: "revision"),
            DesktopOrder.Position(id: row.id, symbol: "ETH-USDT-SWAP", side: row.side, stop: row.stop,
                                  entry: row.entry, remaining: row.remaining, protectionRevision: "revision"),
            DesktopOrder.Position(id: row.id, symbol: symbol, side: row.side, stop: row.stop,
                                  entry: row.entry, remaining: row.remaining, protectionRevision: "older"),
            snapshot(partial: true).positions[0], snapshot(short: false).positions[0]
        ] {
            XCTAssertNil(PaperPositionValues(row: mismatch, position: p, cash: 2000, latest: nil))
        }
        XCTAssertNil(PaperChartPosition(snapshot(mode: "okx_live"), symbol: symbol))
        XCTAssertNil(PaperChartPosition(state, symbol: "ETH-USDT-SWAP"))
    }

    func testZeroBalanceHidesPercentAndMultipleWithoutHidingPnl() throws {
        let state = snapshot()
        let p = try XCTUnwrap(PaperChartPosition(state, symbol: symbol))
        let values = try XCTUnwrap(PaperPositionValues(row: state.positions[0], position: p, cash: 0, latest: nil))
        XCTAssertEqual(values.pnl, -5)
        XCTAssertNil(values.exposure)
        XCTAssertNil(values.balanceReturn)
    }

    func testEditorPreservesChartGuardrailsAndTick() throws {
        let p = try XCTUnwrap(PaperChartPosition(snapshot(), symbol: symbol))
        for raw in ["", "0", "0.12", "0.123", "0.120551", "0.1205", "0.12e-1"] {
            XCTAssertNotNil(p.inputIssue(.stop, text: raw))
        }
        XCTAssertNil(p.inputIssue(.stop, text: "0.12055"))
        XCTAssertNil(p.inputIssue(.target(0), text: "0.117"))
        XCTAssertNotNil(p.inputIssue(.target(1), text: "0.118"))
        XCTAssertNotNil(p.inputIssue(.target(0), text: "0.116"))
    }

    func testInlineAndDedicatedCardsPrioritizeChartSymbolAndExcludeLiveRows() throws {
        let rows = ["ETH", "BTC"].map {
            DesktopOrder.Position(id: $0, symbol: "\($0)-USDT-SWAP", side: "long", stop: "100")
        }
        let market = try DesktopOrder.Market(snapshot(otherPositions: rows), account: "desktop-paper", symbol: symbol)
        XCTAssertEqual(market.paperPositions.map(\.id), ["x", "ETH", "BTC"])
        let live = try DesktopOrder.Market(snapshot(mode: "okx_live"), account: "live", symbol: symbol)
        XCTAssertTrue(live.paperPositions.isEmpty)
    }

    func testReceiptOpensCorrectSection() {
        XCTAssertEqual(PaperBookSection.after("filled"), .positions)
        XCTAssertEqual(PaperBookSection.after("partially_filled"), .positions)
        XCTAssertEqual(PaperBookSection.after("pending"), .orders)
        XCTAssertEqual(PaperBookSection.after("rejected"), .entry)
    }
}

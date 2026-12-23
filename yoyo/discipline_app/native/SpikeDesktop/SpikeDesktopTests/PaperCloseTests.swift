import XCTest
@testable import SpikeDesktop

final class PaperCloseTests: XCTestCase {
    private func size(_ remaining: String = "2.35", step: String = ".05",
                      minimum: String = ".1") throws -> PaperCloseSize {
        try XCTUnwrap(PaperCloseSize(.init(id: "first", symbol: "ETH-USDT-SWAP", side: "short", stop: "1750",
                                           remaining: remaining, protectionRevision: "v1",
                                           closeStep: step, closeMinimum: minimum)))
    }

    func testPresetsFloorToStepAndRecomputeAfterAFirstClose() throws {
        let first = try size()
        XCTAssertEqual([25, 50, 75, 100].map(first.preset), [0.55, 1.15, 1.75, 2.35])
        let close = try XCTUnwrap(PaperClose(first, quantity: first.preset(50)))
        XCTAssertEqual(close.remaining, 1.2)
        let next = try size(close.remaining.description)
        XCTAssertEqual(next.preset(50), 0.6)
        XCTAssertEqual(next.preset(100), 1.2)
        XCTAssertEqual(try size("0.00000012", step: "0.00000001", minimum: "0.00000001").preset(25),
                       Decimal(string: "0.00000003"))
    }

    func testExactQuantityDoesNotRoundOrLeaveDust() throws {
        let terms = try size()
        for text in ["", "0", "-1", "NaN", "2e0", "3", ".05", ".101", "2.3", "2.34999", "100%"] {
            XCTAssertNotNil(terms.issue(DesktopOrder.input(text)), text)
        }
        let exact = try XCTUnwrap(PaperClose(terms, quantity: 0.65))
        XCTAssertEqual(exact.quantity, 0.65)
        XCTAssertEqual(exact.remaining, 1.70)
        XCTAssertNil(terms.issue(0.1))
        XCTAssertNil(terms.issue(2.25))
        let tail = try size("0.04")
        XCTAssertNil(tail.issue(tail.preset(100)))
        XCTAssertNotNil(tail.issue(tail.preset(75)))
    }

    func testNoMissingTradingRulesOrRevisionCanBecomeFullClose() {
        var pos = DesktopOrder.Position(id: "p", symbol: "ETH-USDT-SWAP", side: "long", stop: "99",
                                        remaining: "8", protectionRevision: "v1")
        XCTAssertNil(PaperCloseSize(pos))
        pos.closeStep = "0"
        pos.closeMinimum = "1"
        XCTAssertNil(PaperCloseSize(pos))
        pos.closeStep = "0.01"
        pos.protectionRevision = ""
        XCTAssertNil(PaperCloseSize(pos))
    }

    func testWireBindsExactBaseQuantitySymbolAndRevision() throws {
        let action = try XCTUnwrap(PaperClose(try size(), quantity: 0.55))
        let wire = try DesktopOrderService.encode(action.body)
        let obj = try XCTUnwrap(JSONSerialization.jsonObject(with: wire) as? [String: Any])
        XCTAssertEqual(obj["quantity"] as? String, "0.55")
        XCTAssertEqual(obj["symbol"] as? String, "ETH-USDT-SWAP")
        XCTAssertEqual(obj["protection_revision"] as? String, "v1")
        XCTAssertEqual(obj["confirmed_live"] as? Bool, false)
        XCTAssertEqual(obj["request_id"] as? String, action.body.requestId)
        XCTAssertNil(obj["fraction"])
    }

    func testOnlyMatchingPartialOrFullReceiptIsAccepted() throws {
        let partial = try XCTUnwrap(PaperClose(try size(), quantity: 0.55))
        let full = try XCTUnwrap(PaperClose(try size(), quantity: 2.35))
        func receipt(_ status: String = "reduced", _ quantity: String = "0.550",
                     _ remaining: String = "1.8", id: String = "first", mode: String = "paper") -> DesktopOrder.Receipt {
            .init(id: id, status: status, mode: mode, message: nil, quantity: quantity, remaining: remaining)
        }
        XCTAssertTrue(partial.matches(receipt()))
        XCTAssertTrue(full.matches(receipt("closed", "2.35", "0")))
        XCTAssertFalse(partial.matches(receipt("closed", "2.35", "0")))
        XCTAssertFalse(full.matches(receipt("reduced", "2.35", "0")))
        XCTAssertFalse(partial.matches(receipt("reduced", "0.54")))
        XCTAssertFalse(partial.matches(receipt("reduced", "0.55", "1.9")))
        XCTAssertFalse(partial.matches(receipt(id: "other")))
        XCTAssertFalse(partial.matches(receipt(mode: "okx_live")))
    }
}

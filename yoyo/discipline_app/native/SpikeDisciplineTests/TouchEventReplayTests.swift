import XCTest
@testable import SpikeDiscipline

final class TouchEventReplayTests: XCTestCase {
    func testCanonicalEventIdentityRequiresMondayAndExactEdge() {
        XCTAssertNotNil(TouchEventRoute(id: 1, source: .week,
                                       eventId: "2026-11-02|AAA-USDT-SWAP|lower"))
        XCTAssertNotNil(TouchEventRoute(id: 2, source: .month,
                                       eventId: "2026-11|AAA-USDT-SWAP|upper"))
        XCTAssertNil(TouchEventRoute(id: 3, source: .week,
                                     eventId: "2026-11-03|AAA-USDT-SWAP|lower"))
        XCTAssertNil(TouchEventRoute(id: 4, source: .month,
                                     eventId: "2026-13|AAA-USDT-SWAP|upper"))
        XCTAssertNil(TouchEventRoute(id: 5, source: .week,
                                     eventId: "2026-11-02|AAA-USDT-SWAP|middle"))
    }

    func testWeeklyTouchEventDecodesReclaimsAndSimulationHandling() throws {
        let eventId = "2026-11-02|AAA-USDT-SWAP|lower"
        let data = Data(#"""
        {
          "source":"week",
          "event_id":"2026-11-02|AAA-USDT-SWAP|lower",
          "event":{
            "period":"2026-11-02",
            "symbol":"AAA-USDT-SWAP",
            "side":"lower",
            "level":1.25,
            "candle_ms":1793613600000,
            "observed_ms":1793613900000,
            "source":"live",
            "reclaims":{
              "1H":{"status":"reclaimed","close":1.26,"close_ms":1793617200000},
              "4H":{"status":"not_reclaimed","close":1.24,"close_ms":1793628000000},
              "12H":{"status":"unavailable","close":null,"close_ms":null}
            }
          },
          "processing":{
            "status":"recorded",
            "score":0.61,
            "score_basis":"touch_close",
            "pre_touch_score":0.58,
            "accounts":[
              {"track":"live-wick6x3","status":"funded","stage":"closed","note":null,"position_id":123},
              {"track":"live-wick3x3","status":"no_record","note":"未产生策略记录","position_id":null}
            ]
          }
        }
        """#.utf8)

        let value = try API.decoder.decode(TouchEventEnvelope.self, from: data)
        let route = try XCTUnwrap(TouchEventRoute(id: 1, source: .week, eventId: eventId))
        try value.validate(for: route)

        XCTAssertEqual(value.event.reclaims?["1H"]?.status, "reclaimed")
        XCTAssertEqual(value.event.reclaims?["4H"]?.close, 1.24)
        XCTAssertEqual(value.processing.scoreBasis, "touch_close")
        XCTAssertEqual(value.processing.accounts.map(\.status), ["funded", "no_record"])
        XCTAssertEqual(value.processing.accounts.last?.note, "未产生策略记录")
        XCTAssertEqual(value.processing.accounts.first?.webReplayURL?.absoluteString,
                       "https://spikeok.com/#signals?pane=reclaim&track=live-wick6x3&tab=closed&scope=funded&trade=123&ledger=1")
    }

    func testWebReplayLinkOnlyExistsForPublishedFundedOrShadowPositionStages() {
        let pending = TouchEventAccount(track: "live-wick6x3", status: "funded", stage: "pending_confirm",
                                        note: nil, positionId: 706001)
        let breakeven = TouchEventAccount(track: "live-wick3x3", status: "shadow", stage: "breakeven",
                                          note: nil, positionId: 906001)
        let fillPending = TouchEventAccount(track: "live-wick6x3", status: "pending_fill", stage: "pending_fill",
                                            note: nil, positionId: 706002)
        let missingStage = TouchEventAccount(track: "live-wick3x3", status: "funded", stage: nil,
                                             note: nil, positionId: 906002)

        XCTAssertEqual(pending.webReplayURL?.fragment,
                       "signals?pane=reclaim&track=live-wick6x3&tab=open&scope=funded&trade=706001&ledger=1")
        XCTAssertEqual(breakeven.webReplayURL?.fragment,
                       "signals?pane=reclaim&track=live-wick3x3&tab=open&scope=shadow&trade=906001&ledger=1")
        XCTAssertNil(fillPending.webReplayURL)
        XCTAssertNil(missingStage.webReplayURL)
    }

    func testTouchTimestampMapsToNewYorkMondayForFallbackSelection() throws {
        let formatter = ISO8601DateFormatter()
        let date = try XCTUnwrap(formatter.date(from: "2026-11-02T15:00:00Z"))
        XCTAssertEqual(TouchEventIdentity.weekPeriod(at: date.timeIntervalSince1970 * 1000), "2026-11-02")
    }
}

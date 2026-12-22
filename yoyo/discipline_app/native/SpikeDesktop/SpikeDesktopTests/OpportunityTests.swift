import XCTest
import SwiftUI
@testable import SpikeDesktop

final class OpportunityTests: XCTestCase {
    let a = "AAA-USDT-SWAP", b = "BBB-USDT-SWAP", c = "CCC-USDT-SWAP"
    let now = Date(timeIntervalSince1970: 1_800_000_000)

    func testRetiredOpportunitySourceFallsBackCleanly() {
        XCTAssertEqual(SignalSource(rawValue: "watchlist"), .watchlist)
        XCTAssertNil(SignalSource(rawValue: "opportunity"))
        let visible = WorkspaceStore.visibleFeedChannels(rightSidebarVisible: true, activeDockTab: .signals,
            selectedSource: .watchlist, anyCloudOverlayEnabled: false, anyPaperTradesOverlayEnabled: false)
        XCTAssertEqual(visible, [.watchlistScreener])
    }

    func testSettingsRefreshOnlyForConsumersIncludingHiddenMonthlyDependency() {
        var overlay = ChartOverlayConfig()
        var edited = IndicatorSettings.default
        edited.stochastic.periodK += 1
        XCTAssertFalse(overlay.consumesChange(from: .default, to: edited, period: .h1))
        overlay.showStochastic = true
        XCTAssertTrue(overlay.consumesChange(from: .default, to: edited, period: .h1))
        overlay.showMonthFib = false
        edited = .default
        edited.monthFib.showPriceLabels.toggle()
        XCTAssertFalse(overlay.consumesChange(from: .default, to: edited, period: .h1))
        XCTAssertFalse(overlay.consumesChange(from: .default, to: edited, period: .d1))
    }

    func testPartialFailureKeepsLastGoodTimeAndClearsOnlyOnRecovery() {
        var health = FeedHealth()
        health.record(.prices, error: nil, at: now)
        health.record(.prices, error: URLError(.timedOut))
        health.record(.rules, error: nil, at: now.addingTimeInterval(5))
        let summary = health.summary([.prices, .rules])
        XCTAssertEqual(summary.lastSuccess, now)
        XCTAssertTrue(summary.failure?.contains("超时") == true)
        XCTAssertNil(health.summary([.history, .prices]).lastSuccess)
        health.record(.prices, error: nil, at: now.addingTimeInterval(10))
        XCTAssertNil(health.summary([.prices, .rules]).failure)
    }

    func testChartHistoryIgnoresLiveBarButInvalidatesHistoricalCorrectionsAndZoom() {
        func viewport(_ middle: Double, _ last: Double, _ spacing: CGFloat = 10) -> CandleViewport {
            let bars = [10, middle, 10, last].enumerated().map {
                Candle(time: Double($0.offset) * 3600, open: 10, high: 15, low: 5, close: $0.element)
            }
            let mapper = ChartCoordinateMapper(bars: bars, periodSeconds: 3600,
                plot: CGRect(x: 0, y: 0, width: 400, height: 300), spacing: spacing,
                rightBarPos: 4, priceLow: 1, priceHigh: 20)
            return CandleViewport(mapper: mapper, range: 0...2)
        }
        XCTAssertEqual(viewport(11, 10), viewport(11, 12))
        XCTAssertNotEqual(viewport(11, 10), viewport(12, 10))
        XCTAssertNotEqual(viewport(11, 10), viewport(11, 10, 8))
    }

    private final class VaultStub: NotificationSecretStore {
        var contents: Data?
        var locked = false
        var failRead = false
        func write(_ data: Data) throws {
            guard !locked else { throw CocoaError(.fileWriteNoPermission) }
            contents = data
        }
        func read() throws -> Data {
            guard let contents, !locked, !failRead else { throw CocoaError(.fileReadNoPermission) }
            return contents
        }
        func remove() { contents = nil }
    }

    func testOldProfileMissingFieldsMigratesButCorruptSecretsRemainUntouched() throws {
        let suite = "com.spike.vault.legacy.\(UUID().uuidString)"
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let stub = VaultStub()
        let vault = NotificationVault(defaults: defaults, secrets: stub)
        let corrupt = Data(#"{"customBarkEnabled":true,"barkURL":24}"#.utf8)
        defaults.set(corrupt, forKey: NotificationVault.key)
        XCTAssertNotNil(vault.load().warning)
        XCTAssertNil(stub.contents)
        XCTAssertEqual(defaults.data(forKey: NotificationVault.key), corrupt)
        let partial = Data(#"{"customBarkEnabled":true,"barkURL":"https://example.invalid/old"}"#.utf8)
        defaults.set(partial, forKey: NotificationVault.key)
        XCTAssertTrue(vault.load().profile.hasAnyCustomChannel)
        XCTAssertEqual(vault.load().profile.barkURL, "https://example.invalid/old")
        XCTAssertNotNil(stub.contents)
    }

    func testNotificationMigrationDoesNotDropOriginalOrFallThroughToServer() throws {
        let suite = "com.spike.vault.tests.\(UUID().uuidString)"
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let old = UserNotificationProfile(customBarkEnabled: true, barkURL: "https://example.invalid/private-placeholder",
                                          telegramBotToken: "test-placeholder", telegramChatId: "test-chat")
        let data = try JSONEncoder().encode(old)
        defaults.set(data, forKey: NotificationVault.key)
        let stub = VaultStub()
        let vault = NotificationVault(defaults: defaults, secrets: stub)
        stub.locked = true
        XCTAssertEqual(vault.load().profile, old)
        XCTAssertEqual(defaults.data(forKey: NotificationVault.key), data)
        stub.locked = false
        stub.failRead = true
        XCTAssertNotNil(vault.load().warning)
        XCTAssertEqual(defaults.data(forKey: NotificationVault.key), data)
        stub.failRead = false
        XCTAssertNil(vault.load().warning)
        XCTAssertEqual(vault.load().profile, old)
        let stored = try XCTUnwrap(defaults.data(forKey: NotificationVault.key))
        XCTAssertFalse(String(decoding: stored, as: UTF8.self).contains("placeholder"))
        stub.locked = true
        let locked = vault.load()
        XCTAssertNotNil(locked.warning)
        XCTAssertTrue(locked.profile.hasAnyCustomChannel)
        XCTAssertThrowsError(try vault.save(locked.profile))
        stub.locked = false
        try vault.save(.default)
        XCTAssertNil(stub.contents)
        XCTAssertEqual(vault.load().profile, .default)
    }
}

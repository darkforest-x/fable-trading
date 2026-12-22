import AppKit
import SwiftUI
import XCTest
@testable import SpikeDesktop

final class SymbolPickerTests: XCTestCase {
    @MainActor
    func testHoverCannotRecenterManuallyScrolledResults() async throws {
        let store = WorkspaceStore()
        store.workspacePersistenceReady = false
        store.marketItems = (0..<64).map { index in
            MondayFibMarketItem(symbol: "COIN\(index)-USDT-SWAP", state: nil, high: nil, low: nil,
                                upper: nil, lower: nil, price: 1, candleMs: nil, touches: nil)
        }
        let panel = SymbolPickerSheet(store: store, palette: .resolve(.midnightSlate, systemScheme: .dark),
                                      isPresented: .constant(true))
        let host = NSHostingView(rootView: panel)
        let window = NSWindow(contentRect: NSRect(x: -3500, y: -3000, width: 990, height: 760),
                              styleMask: [.titled, .resizable], backing: .buffered, defer: false)
        window.contentView = host
        window.isReleasedWhenClosed = false
        window.acceptsMouseMovedEvents = true
        window.orderBack(nil)
        defer {
            window.orderOut(nil)
            window.contentView = nil
            window.close()
        }

        func resultList(in view: NSView) -> NSScrollView? {
            if let list = view as? NSScrollView, list.bounds.height > 100 { return list }
            for subview in view.subviews {
                if let list = resultList(in: subview) { return list }
            }
            return nil
        }

        try await Task.sleep(for: .milliseconds(200))
        host.layoutSubtreeIfNeeded()
        let list = try XCTUnwrap(resultList(in: host))
        XCTAssertGreaterThan(list.frame.width, 520)
        XCTAssertGreaterThan(list.frame.height, 370)
        list.contentView.scroll(to: NSPoint(x: 0, y: 576))
        list.reflectScrolledClipView(list.contentView)
        try await Task.sleep(for: .milliseconds(180))
        let offset = list.contentView.bounds.minY
        XCTAssertGreaterThan(offset, 0)

        // Exercise native tracking after the scroll has settled, without a scroll-wheel event.
        for y in [21.0, 319, 44, 340, 19] {
            let point = list.convert(NSPoint(x: 230, y: y), to: nil)
            let motion = try XCTUnwrap(NSEvent.mouseEvent(
                with: .mouseMoved, location: point, modifierFlags: [],
                timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: window.windowNumber,
                context: nil, eventNumber: 0, clickCount: 0, pressure: 0
            ))
            window.sendEvent(motion)
            try await Task.sleep(for: .milliseconds(140))
            XCTAssertEqual(list.contentView.bounds.minY, offset, accuracy: 0.5)
        }

        window.setContentSize(NSSize(width: 960, height: 640))
        try await Task.sleep(for: .milliseconds(120))
        XCTAssertLessThan(list.frame.height, 500)
        XCTAssertGreaterThan(list.frame.height, 370)
    }
}

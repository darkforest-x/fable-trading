import AppKit
import SwiftUI
import XCTest
@testable import SpikeDesktop

final class FavoriteDrawingToolbarTests: XCTestCase {
    @MainActor
    func testSevenFavoritesFitEachDensityAndNarrowChart() {
        let store = WorkspaceStore()
        store.favoriteDrawingTools = [.trend, .hline, .rect, .fib, .long, .short, .hray]
        let toolbar = FavoriteDrawingToolbar(store: store, palette: .playbookOcean)
        for (density, expected) in [(AppDensity.compact, CGSize(width: 314, height: 38)),
                                    (.standard, CGSize(width: 350, height: 44)),
                                    (.comfortable, CGSize(width: 384, height: 48))] {
            let view = toolbar.environment(\.appDensity, density)
            let wide = NSHostingView(rootView: view.fixedSize())
            XCTAssertEqual(wide.fittingSize, expected)
            let narrow = NSHostingView(rootView: view.frame(width: 290))
            XCTAssertEqual(narrow.fittingSize, CGSize(width: 290, height: expected.height))
        }
    }
}

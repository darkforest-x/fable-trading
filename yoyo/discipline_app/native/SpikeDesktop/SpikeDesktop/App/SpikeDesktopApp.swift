import AppKit
import SwiftUI

@main
struct SpikeDesktopApp: App {
    @State private var store = WorkspaceStore()

    var body: some Scene {
        WindowGroup {
            MainTerminalView(store: store)
                .background(DesktopWindowMaximizer(isTranslucent: store.glassMode.isTranslucent))
                .frame(minWidth: 960, minHeight: 640)
                .preferredColorScheme(store.themeMode.colorScheme)
        }
        .windowStyle(.hiddenTitleBar)
        .commands {
            CommandMenu("看盘终端") {
                Button("搜索合约…") { store.openQuickSymbolPicker() }
                    .keyboardShortcut("k", modifiers: .command)

                Button("新建标签页") { store.openTab(symbol: store.activeTab.symbol, period: store.activeTab.period) }
                    .keyboardShortcut("t", modifiers: .command)

                Button("关闭当前标签") { store.closeTab(store.activeTabId) }
                    .keyboardShortcut("w", modifiers: .command)
                    .disabled(store.tabs.count <= 1)

                Divider()

                Button("切换深浅主题") { store.cycleTheme() }
                    .keyboardShortcut("d", modifiers: .command)

                Button("切换对数坐标 (Log)") {
                    store.activeTab.controller.isLogScale.toggle()
                    if store.activeTab.controller.autoScale {
                        store.activeTab.controller.manualDomain = nil
                    }
                }
                .keyboardShortcut("l", modifiers: .option)

                Button("添加价格报警…") {
                    store.openPriceAlertCreator(symbol: store.activeTab.symbol, price: nil)
                }
                .keyboardShortcut("a", modifiers: .option)

                Button("重置图表视图") {
                    store.activeTab.controller.resetToLatest()
                }
                .keyboardShortcut("r", modifiers: .option)

                Button("收起 / 展开右侧栏") { store.rightSidebarVisible.toggle() }
                    .keyboardShortcut("/", modifiers: .command)

                Divider()

                Button("撤销上一条画线") { store.activeTab.undoLastDrawing() }
                    .keyboardShortcut("z", modifiers: .command)

                Button("回到十字光标") {
                    if store.orderSession != nil {
                        store.dismissOrderStep()
                        return
                    }
                    store.activeDrawingTool = .select
                    store.activeTab.controller.draftDrawing = nil
                    store.activeTab.controller.quickMeasure = nil
                }
                .keyboardShortcut(.escape, modifiers: [])
            }
        }
    }
}

/// Expands the main workspace window on initial launch to fill the current display's
/// visible desktop area (keeping macOS menu bar & Dock visible, not entering an isolated Space).
private struct DesktopWindowMaximizer: NSViewRepresentable {
    var isTranslucent: Bool

    func makeNSView(context: Context) -> WindowHostView {
        let v = WindowHostView()
        v.isTranslucent = isTranslucent
        return v
    }

    func updateNSView(_ nsView: WindowHostView, context: Context) {
        nsView.isTranslucent = isTranslucent
        nsView.applyTranslucency()
    }

    final class WindowHostView: NSView {
        var isTranslucent: Bool = true
        private var configured = false

        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            guard let window else { return }
            if !configured {
                configured = true
                window.styleMask.insert(.fullSizeContentView)
                window.isMovableByWindowBackground = false
                window.titleVisibility = .hidden
                window.titlebarAppearsTransparent = true
                if let screen = window.screen ?? NSScreen.main {
                    DispatchQueue.main.async {
                        window.setFrame(screen.visibleFrame, display: true, animate: false)
                    }
                }
            }
            applyTranslucency()
        }

        func applyTranslucency() {
            guard let window else { return }
            if isTranslucent {
                window.isOpaque = false
                window.backgroundColor = .clear
            } else {
                window.isOpaque = true
                window.backgroundColor = .windowBackgroundColor
            }
        }
    }
}

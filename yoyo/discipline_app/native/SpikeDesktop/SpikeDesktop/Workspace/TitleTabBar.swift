import AppKit
import SwiftUI

/// Compact 28px multi-contract tab bar shown ONLY when 2 or more chart tabs are open.
struct MultiTabStrip: View {
    var store: WorkspaceStore
    let palette: TerminalPalette

    var body: some View {
        HStack(spacing: 0) {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 2) {
                    ForEach(store.tabs) { tab in
                        tabItem(tab)
                    }
                    Button {
                        store.openTab(symbol: store.activeTab.symbol, period: store.activeTab.period)
                    } label: {
                        Image(systemName: "plus")
                            .font(.system(size: 10.5, weight: .semibold))
                            .foregroundStyle(palette.textSecondary)
                            .frame(width: 24, height: 24)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .help("新建图表标签 (⌘T)")
                }
                .padding(.horizontal, 8)
            }
            Spacer(minLength: 0)
        }
        .frame(height: 28)
        .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: AppRadius.panel)
    }

    private func tabItem(_ tab: ChartTabState) -> some View {
        let isActive = (tab.id == store.activeTabId)
        let quote = (isActive ? tab.repo.livePrice : nil) ?? store.marketQuotes[tab.symbol] ?? tab.repo.candles.last?.close
        let bullish = tab.repo.candles.last?.isBullish ?? true

        return HStack(spacing: 5) {
            Text(tab.replayPayload != nil ? "回放 · \(tab.replayPayload!.symbol)" : PriceFormatter.tabSymbol(tab.symbol))
                .font(AppFont.caption(isActive ? .semibold : .medium))
                .foregroundStyle(isActive ? palette.textPrimary : palette.textSecondary)

            if tab.replayPayload == nil, let quote {
                Text(PriceFormatter.format(quote))
                    .font(AppFont.monoMicro(.regular))
                    .contentTransition(.numericText())
                    .foregroundStyle(bullish ? palette.bull : palette.bear)
            }

            Button {
                store.closeTab(tab.id)
            } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 8.5, weight: .bold))
                    .foregroundStyle(palette.textMuted)
                    .frame(width: 14, height: 14)
            }
            .buttonStyle(.plain)
        }
        .padding(.horizontal, 10)
        .frame(height: 24)
        .background(isActive ? palette.tabActiveBg : Color.clear)
        .clipShape(RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous))
        .contentShape(Rectangle())
        .onTapGesture { store.selectTab(tab.id) }
    }
}

struct WindowDragArea: NSViewRepresentable {
    func makeNSView(context: Context) -> DragNSView { DragNSView() }
    func updateNSView(_ nsView: DragNSView, context: Context) {}

    final class DragNSView: NSView {
        override var mouseDownCanMoveWindow: Bool { true }
        override func mouseDown(with event: NSEvent) {
            if event.clickCount == 2, let window, let screen = window.screen ?? NSScreen.main {
                window.setFrame(screen.visibleFrame, display: true, animate: true)
            } else {
                window?.performDrag(with: event)
            }
        }
    }
}

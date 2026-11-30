import AppKit
import SwiftUI
import UniformTypeIdentifiers

/// 1:1 TradingView Right-Dock Watchlist / Signals Icon: hollow rectangular bookmark with V-notch bottom & 2 crisp horizontal list lines inside.
struct TVWatchlistBookmarkIcon: View {
    let color: Color

    var body: some View {
        Canvas { ctx, size in
            let w = size.width, h = size.height
            let s = min(w, h)
            let ox = (w - s) * 0.5
            let oy = (h - s) * 0.5
            func pt(_ x: CGFloat, _ y: CGFloat) -> CGPoint {
                CGPoint(x: ox + x / 20.0 * s, y: oy + y / 20.0 * s)
            }
            let st = StrokeStyle(lineWidth: 1.35, lineCap: .round, lineJoin: .round)

            var outline = Path()
            outline.move(to: pt(4.2, 2.8))
            outline.addLine(to: pt(15.8, 2.8))
            outline.addLine(to: pt(15.8, 17.2))
            outline.addLine(to: pt(10.0, 14.0))
            outline.addLine(to: pt(4.2, 17.2))
            outline.closeSubpath()
            ctx.stroke(outline, with: .color(color), style: st)

            var bars = Path()
            bars.move(to: pt(7.0, 6.8)); bars.addLine(to: pt(13.0, 6.8))
            bars.move(to: pt(7.0, 10.2)); bars.addLine(to: pt(13.0, 10.2))
            ctx.stroke(bars, with: .color(color), style: st)
        }
    }
}

/// 1:1 TradingView top-right hollow three-circle more icon (○○○).
struct TVHollowEllipsisIcon: View {
    let color: Color

    var body: some View {
        HStack(spacing: 3) {
            ForEach(0..<3, id: \.self) { _ in
                Circle()
                    .stroke(color, lineWidth: 1.2)
                    .frame(width: 3.6, height: 3.6)
            }
        }
    }
}

/// Isolated per-row hover container so hovering across 200+ list rows ONLY redraws the single hovered row (0 outer sidebar diff!).
struct IsolatedHoverRow<Content: View>: View {
    let selected: Bool
    let palette: TerminalPalette
    let height: CGFloat
    @ViewBuilder let content: (Bool) -> Content

    @State private var isHovered = false

    var body: some View {
        let activeBorder: Color = palette.darkChrome ? Color.white.opacity(0.68) : Color.black.opacity(0.84)
        content(isHovered)
            .padding(.leading, 3)
            .padding(.trailing, 8)
            .frame(height: height)
            .background(
                RoundedRectangle(cornerRadius: 6, style: .continuous)
                    .fill(selected ? palette.rowSelectedBg : (isHovered ? palette.rowHoverBg : Color.clear))
            )
            .overlay(
                RoundedRectangle(cornerRadius: 6, style: .continuous)
                    .stroke(selected ? activeBorder : Color.clear, lineWidth: palette.darkChrome ? 1.25 : 1.35)
            )
            .padding(.horizontal, 2)
            .contentShape(Rectangle())
            .onHover { isHovered = $0 }
            .overlay(alignment: .bottom) {
                if !selected {
                    Rectangle().fill(palette.hairline.opacity(0.40)).frame(height: 1).padding(.horizontal, 8)
                }
            }
    }
}

struct WatchlistReorderDropDelegate: DropDelegate {
    let targetSymbol: String
    let isEnabled: Bool
    @Binding var draggedSymbol: String?
    let store: WorkspaceStore

    func dropEntered(info: DropInfo) {
        guard isEnabled, let source = draggedSymbol, source != targetSymbol else { return }
        withAnimation(.easeOut(duration: 0.14)) {
            store.moveWatchlistSymbol(source, before: targetSymbol)
        }
    }

    func dropUpdated(info: DropInfo) -> DropProposal? {
        DropProposal(operation: isEnabled ? .move : .forbidden)
    }

    func performDrop(info: DropInfo) -> Bool {
        draggedSymbol = nil
        return isEnabled
    }
}

/// Dedicated row view for market-wide spike resonance batches so per-row `@State isExpanded`
/// invalidates directly without getting skipped by `LazyVStack` + `ForEach` closure caching.

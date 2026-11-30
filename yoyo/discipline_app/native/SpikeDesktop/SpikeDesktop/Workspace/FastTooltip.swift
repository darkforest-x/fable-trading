import AppKit
import SwiftUI

enum FastTooltipEdge {
    case trailing
    case leading
    case bottom
    case top
}

/// Singleton borderless floating NSPanel for ultra-crisp (~100ms) TradingView-style tooltips.
/// Floats above NSViewRepresentable canvases, ScrollViews, and window edges without stealing focus.
@MainActor
final class FastTooltipWindowController {
    static let shared = FastTooltipWindowController()

    private var panel: NSPanel?
    private var label: NSTextField?
    private var activeToken: UUID?
    private var lastHideAt: Date = .distantPast

    private init() {}

    var recentlyVisible: Bool {
        Date().timeIntervalSince(lastHideAt) < 0.35 || (panel?.isVisible ?? false)
    }

    func show(text: String, anchorScreenRect: NSRect, edge: FastTooltipEdge, token: UUID) {
        guard !text.isEmpty else { return }
        activeToken = token
        let p = ensurePanel()
        guard let tf = label else { return }

        tf.stringValue = text
        tf.sizeToFit()
        let padX: CGFloat = 10
        let padY: CGFloat = 5
        let size = NSSize(
            width: ceil(tf.frame.width) + padX * 2,
            height: ceil(tf.frame.height) + padY * 2
        )
        tf.frame = NSRect(x: padX, y: padY, width: ceil(tf.frame.width), height: ceil(tf.frame.height))
        p.contentView?.frame = NSRect(origin: .zero, size: size)

        var origin: NSPoint
        switch edge {
        case .trailing:
            origin = NSPoint(
                x: anchorScreenRect.maxX + 8,
                y: anchorScreenRect.midY - size.height * 0.5
            )
        case .leading:
            origin = NSPoint(
                x: anchorScreenRect.minX - size.width - 8,
                y: anchorScreenRect.midY - size.height * 0.5
            )
        case .bottom:
            // AppKit screen coordinates have origin at bottom-left (Y increases upwards)
            origin = NSPoint(
                x: anchorScreenRect.midX - size.width * 0.5,
                y: anchorScreenRect.minY - size.height - 7
            )
        case .top:
            origin = NSPoint(
                x: anchorScreenRect.midX - size.width * 0.5,
                y: anchorScreenRect.maxY + 7
            )
        }

        // Keep tooltip cleanly inside the visible screen bounds
        let screen = NSScreen.screens.first { $0.frame.intersects(anchorScreenRect) } ?? NSScreen.main
        if let vf = screen?.visibleFrame {
            origin.x = min(max(origin.x, vf.minX + 6), vf.maxX - size.width - 6)
            origin.y = min(max(origin.y, vf.minY + 6), vf.maxY - size.height - 6)
        }

        p.setFrame(NSRect(origin: origin, size: size), display: true)
        p.alphaValue = 1
        p.orderFrontRegardless()
    }

    func hide(token: UUID) {
        guard activeToken == token else { return }
        activeToken = nil
        panel?.orderOut(nil)
        lastHideAt = Date()
    }

    private func ensurePanel() -> NSPanel {
        if let panel { return panel }
        let p = NSPanel(
            contentRect: NSRect(x: 0, y: 0, width: 80, height: 26),
            styleMask: [.borderless, .nonactivatingPanel],
            backing: .buffered,
            defer: false
        )
        p.level = .popUpMenu
        p.isOpaque = false
        p.backgroundColor = .clear
        p.hasShadow = true
        p.ignoresMouseEvents = true
        p.hidesOnDeactivate = true
        p.collectionBehavior = [.canJoinAllSpaces, .transient, .ignoresCycle]

        let bg = NSView(frame: NSRect(x: 0, y: 0, width: 80, height: 26))
        bg.wantsLayer = true
        bg.layer?.backgroundColor = NSColor(srgbRed: 0.086, green: 0.094, blue: 0.118, alpha: 0.96).cgColor
        bg.layer?.cornerRadius = 6
        bg.layer?.borderWidth = 1
        bg.layer?.borderColor = NSColor.white.withAlphaComponent(0.14).cgColor

        let tf = NSTextField(labelWithString: "")
        tf.font = NSFont.systemFont(ofSize: 11.5, weight: .medium)
        tf.textColor = NSColor(srgbRed: 0.953, green: 0.957, blue: 0.965, alpha: 1.0)
        tf.lineBreakMode = .byClipping
        bg.addSubview(tf)

        p.contentView = bg
        self.panel = p
        self.label = tf
        return p
    }
}

/// Invisible zero-hit-test anchor view used to read exact screen coordinates of any SwiftUI control.
private struct ScreenRectAnchor: NSViewRepresentable {
    final class Ref {
        weak var view: NSView?
    }
    let ref: Ref

    func makeNSView(context: Context) -> NSView {
        let v = PassthroughAnchorView()
        ref.view = v
        return v
    }

    func updateNSView(_ nsView: NSView, context: Context) {
        ref.view = nsView
    }

    private final class PassthroughAnchorView: NSView {
        override func hitTest(_ point: NSPoint) -> NSView? { nil }
    }
}

/// Instant (~100ms, 0ms when gliding between sibling icons) TradingView-style native floating tooltip.
struct FastTooltipModifier: ViewModifier {
    let text: String
    let edge: FastTooltipEdge
    let darkChrome: Bool

    @State private var token = UUID()
    @State private var anchorRef = ScreenRectAnchor.Ref()
    @State private var isHovering = false
    @State private var delayTask: Task<Void, Never>?

    func body(content: Content) -> some View {
        content
            .background(ScreenRectAnchor(ref: anchorRef).allowsHitTesting(false))
            .onHover { inside in
                isHovering = inside
                delayTask?.cancel()
                if inside {
                    let waitMs = FastTooltipWindowController.shared.recentlyVisible ? 20 : 100
                    delayTask = Task {
                        try? await Task.sleep(for: .milliseconds(waitMs))
                        guard !Task.isCancelled else { return }
                        await MainActor.run {
                            guard isHovering,
                                  let view = anchorRef.view,
                                  let win = view.window else { return }
                            let inWin = view.convert(view.bounds, to: nil)
                            let inScreen = win.convertToScreen(inWin)
                            FastTooltipWindowController.shared.show(
                                text: text,
                                anchorScreenRect: inScreen,
                                edge: edge,
                                token: token
                            )
                        }
                    }
                } else {
                    FastTooltipWindowController.shared.hide(token: token)
                }
            }
            .onDisappear {
                delayTask?.cancel()
                FastTooltipWindowController.shared.hide(token: token)
            }
    }
}

extension View {
    func fastTooltip(_ text: String, edge: FastTooltipEdge = .trailing, darkChrome: Bool = true) -> some View {
        modifier(FastTooltipModifier(text: text, edge: edge, darkChrome: darkChrome))
    }
}

/// Clean wrapping flow layout for compact pill badges (used by market-wide alarm cards).
struct FlowTagLayout: Layout {
    var spacing: CGFloat = 5
    var lineSpacing: CGFloat = 5

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let maxW: CGFloat = {
            if let w = proposal.width, w.isFinite, w > 0 { return w }
            return 260
        }()
        var x: CGFloat = 0
        var y: CGFloat = 0
        var rowH: CGFloat = 0
        for sub in subviews {
            let sz = sub.sizeThatFits(.unspecified)
            if x > 0 && x + sz.width > maxW {
                x = 0
                y += rowH + lineSpacing
                rowH = 0
            }
            rowH = max(rowH, sz.height)
            x += sz.width + spacing
        }
        return CGSize(width: maxW, height: y + rowH)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var x = bounds.minX
        var y = bounds.minY
        var rowH: CGFloat = 0
        for sub in subviews {
            let sz = sub.sizeThatFits(.unspecified)
            if x > bounds.minX && x + sz.width > bounds.maxX {
                x = bounds.minX
                y += rowH + lineSpacing
                rowH = 0
            }
            sub.place(at: CGPoint(x: x, y: y), proposal: ProposedViewSize(sz))
            rowH = max(rowH, sz.height)
            x += sz.width + spacing
        }
    }
}

import AppKit
import SwiftUI

/// Native macOS AppKit `NSVisualEffectView` wrapper providing zero-jank GPU translucent glass
/// (supports both `.behindWindow` desktop wallpaper vibrancy and `.withinWindow` frosted popover/modal cards).
struct VisualEffectBlur: NSViewRepresentable {
    var material: NSVisualEffectView.Material
    var blendingMode: NSVisualEffectView.BlendingMode
    var isEmphasized: Bool = false

    func makeNSView(context: Context) -> NSVisualEffectView {
        let view = NSVisualEffectView()
        view.material = material
        view.blendingMode = blendingMode
        view.state = .active
        view.isEmphasized = isEmphasized
        return view
    }

    func updateNSView(_ nsView: NSVisualEffectView, context: Context) {
        if nsView.material != material { nsView.material = material }
        if nsView.blendingMode != blendingMode { nsView.blendingMode = blendingMode }
        if nsView.state != .active { nsView.state = .active }
        if nsView.isEmphasized != isEmphasized { nsView.isEmphasized = isEmphasized }
    }
}

/// Full-window desktop glass backdrop placed behind the entire workspace shell.
/// Uses a SINGLE GPU-accelerated behind-window vibrancy view for the whole shell (eliminating stacked multi-pass blur jank during list scrolling).
struct WindowGlassBackdrop: View {
    let mode: GlassAppearanceMode
    let palette: TerminalPalette

    var body: some View {
        ZStack {
            if mode.isTranslucent {
                VisualEffectBlur(
                    material: {
                        switch mode {
                        case .liquid:
                            return palette.darkChrome ? .hudWindow : .popover
                        case .subtle:
                            return palette.darkChrome ? .sidebar : .underWindowBackground
                        case .solid:
                            return .windowBackground
                        }
                    }(),
                    blendingMode: .behindWindow,
                    isEmphasized: mode == .liquid
                )
            }
            palette.gutterBg.opacity(mode.gutterOpacity(dark: palette.darkChrome))
        }
        .ignoresSafeArea()
    }
}

/// Reusable framework-level glass panel modifier giving every chrome panel, sidebar, and modal
/// genuine airy liquid-glass refraction, crisp specular top rim highlight, optional Solid-Canvas Guard,
/// and dual-layer ambient shadows for floating modals.
struct GlassPanelModifier: ViewModifier {
    let mode: GlassAppearanceMode
    let palette: TerminalPalette
    var cornerRadius: CGFloat = AppRadius.panel
    var isModal: Bool = false
    var useCanvasTint: Bool = false
    var solidCanvasGuard: Bool = false

    static func effectiveTintOpacity(
        mode: GlassAppearanceMode,
        isDark: Bool,
        isModal: Bool,
        useCanvasTint: Bool,
        solidCanvasGuard: Bool
    ) -> Double {
        if useCanvasTint && solidCanvasGuard { return 1.0 }
        if !mode.isTranslucent { return 1.0 }
        if isModal {
            return mode == .liquid
                ? (isDark ? 0.56 : 0.66)
                : (isDark ? 0.78 : 0.84)
        }
        return useCanvasTint
            ? mode.canvasTintOpacity(dark: isDark)
            : mode.chromeTintOpacity(dark: isDark)
    }

    func body(content: Content) -> some View {
        let isDark = useCanvasTint ? palette.darkCanvas : palette.darkChrome
        let effectiveTranslucent = mode.isTranslucent && !(useCanvasTint && solidCanvasGuard)
        let tintColor = useCanvasTint ? palette.canvasBg : palette.chromeBg
        let tintOpacity = Self.effectiveTintOpacity(
            mode: mode,
            isDark: isDark,
            isModal: isModal,
            useCanvasTint: useCanvasTint,
            solidCanvasGuard: solidCanvasGuard
        )

        let sheenTopOpacity: Double = {
            guard effectiveTranslucent else { return 0 }
            if mode == .liquid {
                return isDark ? (isModal ? 0.14 : 0.085) : (isModal ? 0.42 : 0.34)
            }
            return isDark ? 0.04 : 0.16
        }()

        let rimTop: Color = {
            if !effectiveTranslucent && !isModal { return palette.hairline }
            if mode == .liquid || isModal {
                return isDark
                    ? Color.white.opacity(isModal ? 0.24 : 0.17)
                    : Color.white.opacity(isModal ? 0.90 : 0.80)
            }
            return isDark
                ? Color.white.opacity(isModal ? 0.16 : 0.10)
                : Color.white.opacity(isModal ? 0.72 : 0.55)
        }()

        let rimBottom: Color = {
            if !effectiveTranslucent && !isModal { return palette.hairline }
            if mode == .liquid || isModal {
                return isDark
                    ? Color.white.opacity(isModal ? 0.08 : 0.05)
                    : Color.black.opacity(isModal ? 0.10 : 0.07)
            }
            return isDark ? Color.white.opacity(0.05) : Color.black.opacity(0.06)
        }()

        content
            .background {
                ZStack {
                    if isModal && mode.isTranslucent {
                        VisualEffectBlur(
                            material: isDark ? .hudWindow : .popover,
                            blendingMode: .withinWindow,
                            isEmphasized: mode == .liquid
                        )
                    }
                    tintColor.opacity(tintOpacity)
                    if effectiveTranslucent {
                        LinearGradient(
                            colors: [
                                Color.white.opacity(sheenTopOpacity),
                                Color.white.opacity(sheenTopOpacity * 0.18),
                                Color.clear
                            ],
                            startPoint: .topLeading,
                            endPoint: .bottomTrailing
                        )
                    }
                }
            }
            .clipShape(RoundedRectangle(cornerRadius: cornerRadius, style: .continuous))
            .overlay {
                if effectiveTranslucent || isModal || (useCanvasTint && solidCanvasGuard && mode.isTranslucent) {
                    RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                        .strokeBorder(
                            LinearGradient(
                                colors: [rimTop, rimBottom],
                                startPoint: .topLeading,
                                endPoint: .bottomTrailing
                            ),
                            lineWidth: (mode == .liquid || isModal) ? 1.0 : 0.75
                        )
                        .allowsHitTesting(false)
                }
            }
            .shadow(color: isModal ? Color.black.opacity(isDark ? 0.44 : 0.12) : .clear, radius: isModal ? 22 : 0, x: 0, y: isModal ? 12 : 0)
            .shadow(color: isModal ? Color.black.opacity(isDark ? 0.28 : 0.07) : .clear, radius: isModal ? 5 : 0, x: 0, y: isModal ? 2 : 0)
    }
}

extension View {
    func glassPanel(
        mode: GlassAppearanceMode,
        palette: TerminalPalette,
        cornerRadius: CGFloat = AppRadius.panel,
        isModal: Bool = false,
        useCanvasTint: Bool = false,
        solidCanvasGuard: Bool = false
    ) -> some View {
        modifier(GlassPanelModifier(
            mode: mode,
            palette: palette,
            cornerRadius: cornerRadius,
            isModal: isModal,
            useCanvasTint: useCanvasTint,
            solidCanvasGuard: solidCanvasGuard
        ))
    }
}

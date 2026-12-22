import AppKit
import SwiftUI

/// 3-tier concentric corner radius scale (10pt outer shell panels -> 7pt inner cards -> 5pt controls/pills).
enum AppRadius {
    static let panel: CGFloat = 10
    static let card: CGFloat = 7
    static let pill: CGFloat = 5
}

/// 5-step legible typography scale for dense trading terminals (eliminates sub-10pt tiny labels).
enum AppFont {
    static func primary(_ weight: Font.Weight = .regular, density: AppDensity = .standard) -> Font {
        .system(size: density.primaryFontSize, weight: weight)
    }

    static func monoPrimary(_ weight: Font.Weight = .medium, density: AppDensity = .standard) -> Font {
        .system(size: density.primaryFontSize, weight: weight, design: .monospaced)
    }

    static func micro(_ weight: Font.Weight = .medium) -> Font { .system(size: 10.5, weight: weight) }
    static func caption(_ weight: Font.Weight = .regular) -> Font { .system(size: 11, weight: weight) }
    static func body(_ weight: Font.Weight = .regular) -> Font { .system(size: 12, weight: weight) }
    static func subhead(_ weight: Font.Weight = .semibold) -> Font { .system(size: 13, weight: weight) }
    static func kpi(_ weight: Font.Weight = .semibold) -> Font { .system(size: 15.5, weight: weight) }

    static func monoMicro(_ weight: Font.Weight = .medium) -> Font { .system(size: 10.5, weight: weight, design: .monospaced) }
    static func monoCaption(_ weight: Font.Weight = .regular) -> Font { .system(size: 11, weight: weight, design: .monospaced) }
    static func monoBody(_ weight: Font.Weight = .medium) -> Font { .system(size: 12, weight: weight, design: .monospaced) }
}

/// Unified 4-tier motion choreography automatically respecting macOS "Reduce Motion".
enum AppMotion {
    static var prefersReducedMotion: Bool {
        NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
    }

    /// Hover, press micro-feedback, badge tint transitions (120ms).
    static var micro: Animation {
        prefersReducedMotion ? .linear(duration: 0.06) : .easeOut(duration: 0.12)
    }

    /// Sliding segmented pills, tab underlines, dock selection indicators (200ms).
    static var snappy: Animation {
        prefersReducedMotion ? .linear(duration: 0.08) : .snappy(duration: 0.20, extraBounce: 0.02)
    }

    /// Popovers, modal overlays, floating toast banners (240ms).
    static var sheet: Animation {
        prefersReducedMotion ? .linear(duration: 0.10) : .spring(response: 0.24, dampingFraction: 0.88)
    }

    /// Sidebar collapse/expand, bottom drawer transitions (260ms).
    static var drawer: Animation {
        prefersReducedMotion ? .linear(duration: 0.10) : .snappy(duration: 0.26, extraBounce: 0.02)
    }
}

/// Subtle physical press-down damping (0.97 scale) for interactive buttons & icon pills.
struct TactileButtonStyle: ButtonStyle {
    var pressedScale: CGFloat = 0.97

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(configuration.isPressed && !AppMotion.prefersReducedMotion ? pressedScale : 1.0)
            .opacity(configuration.isPressed ? 0.88 : 1.0)
            .animation(AppMotion.micro, value: configuration.isPressed)
    }
}

/// Dual-layer contact + ambient shadow matching native macOS Pro popovers & floating modals.
struct ProPopoverShadowModifier: ViewModifier {
    let dark: Bool
    var elevated: Bool = true

    func body(content: Content) -> some View {
        if elevated {
            content
                .shadow(color: Color.black.opacity(dark ? 0.44 : 0.12), radius: 22, x: 0, y: 12)
                .shadow(color: Color.black.opacity(dark ? 0.28 : 0.07), radius: 5, x: 0, y: 2)
        } else {
            content
                .shadow(color: Color.black.opacity(dark ? 0.28 : 0.07), radius: 10, x: 0, y: 4)
        }
    }
}

extension View {
    func proPopoverShadow(dark: Bool, elevated: Bool = true) -> some View {
        modifier(ProPopoverShadowModifier(dark: dark, elevated: elevated))
    }
}

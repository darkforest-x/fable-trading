import AppKit
import SwiftUI

// MARK: - Native macOS Borderless Fullscreen Window Presenter (Edge-to-Edge Physical Display Takeover)

private final class FullscreenAlarmWindow: NSWindow {
    var onEscape: (() -> Void)?

    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { true }

    override func cancelOperation(_ sender: Any?) {
        onEscape?()
    }

    override func keyDown(with event: NSEvent) {
        if event.keyCode == 53 { // Escape
            onEscape?()
            return
        }
        super.keyDown(with: event)
    }
}

@MainActor
final class GlobalAlarmFullscreenPresenter {
    static let shared = GlobalAlarmFullscreenPresenter()

    private var window: FullscreenAlarmWindow?
    private var hostingView: NSHostingView<GlobalSpikeAlarmOverlay>?
    private var isShowing: Bool = false

    private static var isRunningTests: Bool {
        ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] != nil
    }

    func sync(presented: Bool, store: WorkspaceStore, palette: TerminalPalette) {
        guard !Self.isRunningTests else { return }
        if presented {
            show(store: store, palette: palette)
        } else {
            hide()
        }
    }

    func focusMainAppWindow() {
        NSApp.activate(ignoringOtherApps: true)
        if let mainWin = NSApp.windows.first(where: { !($0 is FullscreenAlarmWindow) && $0.canBecomeKey }) {
            mainWin.makeKeyAndOrderFront(nil)
        }
    }

    private func show(store: WorkspaceStore, palette: TerminalPalette) {
        let rootView = GlobalSpikeAlarmOverlay(store: store, palette: palette)
        if let existing = window, isShowing {
            hostingView?.rootView = rootView
            if let screen = targetScreen(), existing.frame != screen.frame {
                existing.setFrame(screen.frame, display: true)
            }
            if !existing.isVisible {
                existing.makeKeyAndOrderFront(nil)
            }
            return
        }

        let screenFrame = targetScreen()?.frame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let win = FullscreenAlarmWindow(
            contentRect: screenFrame,
            styleMask: [.borderless, .fullSizeContentView],
            backing: .buffered,
            defer: false
        )
        win.setFrame(screenFrame, display: true)
        win.level = .screenSaver
        win.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .ignoresCycle]
        win.isOpaque = false
        win.backgroundColor = .clear
        win.hasShadow = false
        win.isReleasedWhenClosed = false
        win.ignoresMouseEvents = false
        win.onEscape = { [weak store] in
            store?.globalSpikeAlarm.minimize()
        }

        let hosting = NSHostingView(rootView: rootView)
        hosting.frame = NSRect(origin: .zero, size: screenFrame.size)
        hosting.autoresizingMask = [.width, .height]
        win.contentView = hosting

        self.window = win
        self.hostingView = hosting
        self.isShowing = true

        win.alphaValue = 0
        NSApp.activate(ignoringOtherApps: true)
        win.makeKeyAndOrderFront(nil)
        NSAnimationContext.runAnimationGroup { ctx in
            ctx.duration = AppMotion.prefersReducedMotion ? 0.08 : 0.22
            ctx.timingFunction = CAMediaTimingFunction(name: .easeOut)
            win.animator().alphaValue = 1.0
        }
    }

    private func hide() {
        guard isShowing, let win = window else { return }
        isShowing = false
        NSAnimationContext.runAnimationGroup({ ctx in
            ctx.duration = AppMotion.prefersReducedMotion ? 0.06 : 0.22
            ctx.timingFunction = CAMediaTimingFunction(name: .easeIn)
            win.animator().alphaValue = 0.0
        }, completionHandler: { [weak self, weak win] in
            Task { @MainActor in
                guard let self else { return }
                // Only tear down if not re-shown during fade-out
                guard !self.isShowing, let win, self.window === win else { return }
                win.orderOut(nil)
                win.contentView = nil
                self.hostingView = nil
                self.window = nil
            }
        })
    }

    private func targetScreen() -> NSScreen? {
        if let activeScreen = NSApp.windows.first(where: { !($0 is FullscreenAlarmWindow) && $0.isVisible })?.screen {
            return activeScreen
        }
        return NSScreen.main ?? NSScreen.screens.first
    }
}

// MARK: - 120Hz Fullscreen Cinematic Ambient FX (1:1 Parity with Web spike-alarm.js sirenMotion + particleField)

private struct AlarmStreakParticle {
    let xNorm: Double
    let yPhase: Double
    let speed: Double
    let length: Double
    let alpha: Double
    let width: CGFloat
}

private struct FullscreenAlarmFXBackground: View {
    let accent: Color
    let glow: Color
    let downward: Bool
    let surgeNonce: Int

    @State private var startedAt: Date = Date()
    @State private var lastSurgeAt: Date = Date()

    private static let particles: [AlarmStreakParticle] = (0..<112).map { i in
        // Deterministic golden-ratio / LCG scatter (zero allocation during 120Hz frames)
        func hash(_ n: Int) -> Double {
            var x = UInt64(bitPattern: Int64(n &* 2654435761))
            x ^= x >> 13
            x &*= 0x5bd1e995
            x ^= x >> 15
            return Double(x % 10_000) / 10_000.0
        }
        return AlarmStreakParticle(
            xNorm: hash(i * 7 + 1),
            yPhase: hash(i * 7 + 2),
            speed: 55.0 + hash(i * 7 + 3) * 165.0,
            length: 14.0 + hash(i * 7 + 4) * 52.0,
            alpha: 0.14 + hash(i * 7 + 5) * 0.56,
            width: hash(i * 7 + 6) < 0.20 ? 2.0 : 1.15
        )
    }

    var body: some View {
        let reduced = AppMotion.prefersReducedMotion
        ZStack {
            // Own dark visual command boundary (#06090E, independent of light/dark terminal theme)
            Color(hex: 0x06090E)

            if reduced {
                staticAmbientLayers
            } else {
                TimelineView(.animation(minimumInterval: 1.0 / 60.0)) { timeline in
                    let t = timeline.date.timeIntervalSince(startedAt)
                    let sinceSurge = max(0, timeline.date.timeIntervalSince(lastSurgeAt))
                    let boost = max(0, 1.0 - sinceSurge / 1.35)
                    let edgePulse = 0.38 + 0.62 * (0.5 + 0.5 * sin(t * 2.0 * .pi / 1.8))
                    let vignettePulse = 0.72 + 0.28 * (0.5 + 0.5 * sin(t * 2.0 * .pi / 3.2))

                    ZStack {
                        // Layer 1: Directional glowing particle streak field
                        Canvas { ctx, size in
                            guard size.width > 10, size.height > 10 else { return }
                            ctx.blendMode = .plusLighter
                            let dir: Double = downward ? 1.0 : -1.0
                            let h = Double(size.height)
                            let w = Double(size.width)
                            let span = h + 120.0
                            let speedMult = 1.0 + boost * 2.3
                            let lenMult = 1.0 + boost * 1.4

                            for p in Self.particles {
                                let rawY = (p.yPhase * span + dir * t * p.speed * speedMult).truncatingRemainder(dividingBy: span)
                                let y = (rawY < 0 ? rawY + span : rawY) - 60.0
                                let x = p.xNorm * w
                                let tailLen = p.length * lenMult
                                var path = Path()
                                path.move(to: CGPoint(x: x, y: y))
                                path.addLine(to: CGPoint(x: x, y: y - dir * tailLen))
                                let a = min(0.92, p.alpha * (0.34 + boost * 0.45))
                                ctx.stroke(
                                    path,
                                    with: .color(glow.opacity(a)),
                                    style: StrokeStyle(lineWidth: p.width, lineCap: .round)
                                )
                            }
                        }

                        // Layer 2: Top radial aurora tint & breathing vignette
                        GeometryReader { geo in
                            let w = geo.size.width
                            let h = geo.size.height

                            RadialGradient(
                                colors: [accent.opacity(0.24), accent.opacity(0.06), .clear],
                                center: UnitPoint(x: 0.5, y: 0.0),
                                startRadius: 10,
                                endRadius: max(w, h) * 0.62
                            )

                            RadialGradient(
                                colors: [.clear, Color(hex: 0x05070A).opacity(0.55), accent.opacity(0.22)],
                                center: .center,
                                startRadius: min(w, h) * 0.34,
                                endRadius: max(w, h) * 0.78
                            )
                            .opacity(vignettePulse)

                            // Layer 3: Fullscreen directional scanning light band (3.6s loop)
                            let scanCycle = t.truncatingRemainder(dividingBy: 4.0)
                            let scanP = min(1.0, scanCycle / 3.2)
                            let scanAlpha = scanCycle < 3.2 ? sin(scanP * .pi) * 0.85 : 0.0
                            let scanY = downward
                                ? (-0.20 * h + scanP * 1.40 * h)
                                : (1.20 * h - scanP * 1.40 * h)
                            LinearGradient(
                                colors: [.clear, glow.opacity(0.14), .clear],
                                startPoint: .top,
                                endPoint: .bottom
                            )
                            .frame(width: w, height: h * 0.20)
                            .offset(y: scanY)
                            .opacity(scanAlpha)

                            // Layer 4: Center radial entry/surge shockwave burst (1.05s exponential ease-out)
                            if sinceSurge < 1.15 {
                                let bp = min(1.0, sinceSurge / 1.05)
                                let eased = 1.0 - pow(1.0 - bp, 4.0)
                                let scale = 0.14 + eased * 2.55
                                let burstAlpha = (1.0 - bp) * 0.90
                                Circle()
                                    .fill(
                                        RadialGradient(
                                            colors: [glow.opacity(0.45), accent.opacity(0.18), .clear],
                                            center: .center,
                                            startRadius: 10,
                                            endRadius: max(w, h) * 0.44
                                        )
                                    )
                                    .frame(width: max(w, h) * 0.85, height: max(w, h) * 0.85)
                                    .scaleEffect(scale)
                                    .opacity(burstAlpha)
                                    .position(x: w * 0.5, y: h * 0.36)
                            }
                        }

                        // Layer 5: Fullscreen breathing neon edge frame
                        Rectangle()
                            .strokeBorder(accent.opacity(0.75 * edgePulse), lineWidth: 2.0)
                            .overlay(
                                Rectangle()
                                    .strokeBorder(glow.opacity(0.32 * edgePulse), lineWidth: 10.0)
                                    .blur(radius: 14)
                            )
                    }
                }
            }
        }
        .ignoresSafeArea()
        .allowsHitTesting(false)
        .onAppear {
            startedAt = Date()
            lastSurgeAt = Date()
        }
        .onChange(of: surgeNonce) { _, _ in
            lastSurgeAt = Date()
        }
    }

    private var staticAmbientLayers: some View {
        ZStack {
            RadialGradient(
                colors: [accent.opacity(0.20), .clear],
                center: .top,
                startRadius: 10,
                endRadius: 680
            )
            Rectangle()
                .strokeBorder(accent.opacity(0.60), lineWidth: 2)
        }
    }
}

// MARK: - Direction Badge with Triple Staggered Radar Ripples

private struct RadarDirectionBadge: View {
    let iconName: String
    let accent: Color
    let glow: Color

    @State private var startedAt: Date = Date()

    var body: some View {
        let reduced = AppMotion.prefersReducedMotion
        ZStack {
            if !reduced {
                TimelineView(.animation(minimumInterval: 1.0 / 60.0)) { timeline in
                    let t = timeline.date.timeIntervalSince(startedAt)
                    ZStack {
                        ForEach(0..<3, id: \.self) { i in
                            let phase = ((t + Double(i) * 0.6).truncatingRemainder(dividingBy: 1.8)) / 1.8
                            let eased = 1.0 - pow(1.0 - phase, 2.2)
                            RoundedRectangle(cornerRadius: 14, style: .continuous)
                                .stroke(glow.opacity((1.0 - phase) * 0.85), lineWidth: 1.6)
                                .frame(width: 48, height: 48)
                                .scaleEffect(0.72 + eased * 1.55)
                        }
                    }
                }
            }

            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .fill(accent.opacity(0.20))
                .frame(width: 48, height: 48)
                .overlay(
                    RoundedRectangle(cornerRadius: 14, style: .continuous)
                        .stroke(glow.opacity(0.65), lineWidth: 1.3)
                )
                .shadow(color: accent.opacity(0.45), radius: 18)

            Image(systemName: iconName)
                .font(.system(size: 22, weight: .bold))
                .foregroundStyle(glow)
        }
        .frame(width: 56, height: 56)
        .onAppear { startedAt = Date() }
    }
}

// MARK: - Native Fullscreen Dark Interactive K-Line Stage (1m / 5m / 15m / 1H Live Candles + Level Guides)

private struct AlarmFullscreenChartStage: View {
    let symbol: String
    let accent: Color
    let glow: Color
    let referencePrice: Double?
    let referenceLabel: String?
    let targetPrice: Double?
    let focusTimeMs: Double?
    let badgeText: String?
    let initialPeriod: CandlePeriod

    @State private var period: CandlePeriod = .m5
    @State private var candles: [Candle] = []
    @State private var loading: Bool = false
    @State private var loadError: String? = nil
    @State private var loadNonce: Int = 0

    private let supportedPeriods: [CandlePeriod] = [.m1, .m5, .m15, .h1]

    var body: some View {
        let lastPx = candles.last?.close
        VStack(spacing: 0) {
            // Stage Header
            HStack(spacing: 10) {
                CoinAvatarView(symbol: symbol, size: 22)
                Text(PriceFormatter.shortSymbol(symbol))
                    .font(.system(size: 16, weight: .bold, design: .monospaced))
                    .foregroundStyle(.white)
                Text("OKX 永续")
                    .font(.system(size: 10.5, weight: .medium))
                    .foregroundStyle(Color(hex: 0x8B98AB))

                if let px = lastPx {
                    Text(PriceFormatter.format(px))
                        .font(.system(size: 14, weight: .semibold, design: .monospaced))
                        .monospacedDigit()
                        .foregroundStyle(Color(hex: 0xD7E2EE))
                }

                if let badgeText, !badgeText.isEmpty {
                    Text(badgeText)
                        .font(.system(size: 10.5, weight: .semibold, design: .monospaced))
                        .foregroundStyle(glow)
                        .padding(.horizontal, 8)
                        .padding(.vertical, 3)
                        .background(accent.opacity(0.18))
                        .overlay(Capsule().stroke(accent.opacity(0.45), lineWidth: 0.9))
                        .clipShape(Capsule())
                }

                Spacer(minLength: 8)

                // Period selector pills
                HStack(spacing: 2) {
                    ForEach(supportedPeriods) { p in
                        let sel = (p == period)
                        Button {
                            guard period != p else { return }
                            period = p
                        } label: {
                            Text(p.label)
                                .font(.system(size: 11, weight: sel ? .bold : .medium, design: .monospaced))
                                .foregroundStyle(sel ? Color.white : Color(hex: 0x8B98AB))
                                .padding(.horizontal, 9)
                                .padding(.vertical, 4)
                                .background(sel ? accent : Color.clear)
                                .clipShape(RoundedRectangle(cornerRadius: 6, style: .continuous))
                        }
                        .buttonStyle(.plain)
                    }
                }
                .padding(3)
                .background(Color(hex: 0x06090E).opacity(0.85))
                .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).stroke(Color.white.opacity(0.08), lineWidth: 1))
                .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))

                Button {
                    loadNonce += 1
                } label: {
                    Image(systemName: "arrow.clockwise")
                        .font(.system(size: 11.5, weight: .semibold))
                        .foregroundStyle(Color(hex: 0x8B98AB))
                        .frame(width: 28, height: 28)
                        .background(Color.white.opacity(0.05))
                        .overlay(RoundedRectangle(cornerRadius: 7, style: .continuous).stroke(Color.white.opacity(0.09), lineWidth: 1))
                        .clipShape(RoundedRectangle(cornerRadius: 7, style: .continuous))
                }
                .buttonStyle(.plain)
                .help("刷新 K 线")
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 9)
            .background(Color(hex: 0x0E141E).opacity(0.95))
            .overlay(alignment: .bottom) { Rectangle().fill(Color.white.opacity(0.07)).frame(height: 1) }

            // Chart Canvas Body
            ZStack {
                Color(hex: 0x070B11)

                if !candles.isEmpty {
                    darkCandleCanvas
                }

                if loading && candles.isEmpty {
                    VStack(spacing: 10) {
                        ProgressView()
                            .controlSize(.regular)
                            .tint(glow)
                        Text("正在加载 \(PriceFormatter.shortSymbol(symbol)) · \(period.label) K 线…")
                            .font(.system(size: 12, weight: .medium))
                            .foregroundStyle(Color(hex: 0x94A3B8))
                    }
                } else if let err = loadError, candles.isEmpty {
                    VStack(spacing: 10) {
                        Text(err)
                            .font(.system(size: 12))
                            .foregroundStyle(Color(hex: 0x94A3B8))
                        Button("重试加载") { loadNonce += 1 }
                            .font(.system(size: 11.5, weight: .semibold))
                            .foregroundStyle(.white)
                            .padding(.horizontal, 14)
                            .padding(.vertical, 6)
                            .background(accent.opacity(0.28))
                            .overlay(Capsule().stroke(glow.opacity(0.55), lineWidth: 1))
                            .clipShape(Capsule())
                            .buttonStyle(.plain)
                    }
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .stroke(Color.white.opacity(0.09), lineWidth: 1)
        )
        .onAppear {
            period = initialPeriod
        }
        .task(id: "\(symbol)|\(period.rawValue)|\(loadNonce)|\(Int64(focusTimeMs ?? 0))") {
            await fetchCandles()
        }
    }

    private var darkCandleCanvas: some View {
        Canvas { ctx, size in
            guard candles.count >= 2, size.width > 80, size.height > 80 else { return }
            let axisW: CGFloat = 76
            let bottomH: CGFloat = 24
            let topPad: CGFloat = 14
            let plot = CGRect(x: 10, y: topPad, width: size.width - axisW - 14, height: size.height - topPad - bottomH)
            guard plot.width > 40, plot.height > 40 else { return }

            let visible = Array(candles.suffix(110))
            let n = visible.count
            var pLo = visible.map(\.low).min() ?? 0
            var pHi = visible.map(\.high).max() ?? 1
            if let ref = referencePrice, ref > 0 { pLo = min(pLo, ref); pHi = max(pHi, ref) }
            if let tp = targetPrice, tp > 0 { pLo = min(pLo, tp); pHi = max(pHi, tp) }
            let pad = max((pHi - pLo) * 0.08, pHi * 0.002)
            pLo -= pad
            pHi += pad
            let span = max(1e-12, pHi - pLo)

            func yFor(_ price: Double) -> CGFloat {
                plot.minY + CGFloat((pHi - price) / span) * plot.height
            }
            let stepX = plot.width / CGFloat(max(n, 1))
            let bodyW = max(2.0, min(11.0, floor(stepX * 0.66)))
            func xFor(_ idx: Int) -> CGFloat {
                plot.minX + (CGFloat(idx) + 0.5) * stepX
            }

            // Grid lines + right price axis labels
            let gridLevels = 5
            for i in 0...gridLevels {
                let frac = Double(i) / Double(gridLevels)
                let price = pHi - frac * span
                let y = floor(yFor(price)) + 0.5
                var gPath = Path()
                gPath.move(to: CGPoint(x: plot.minX, y: y))
                gPath.addLine(to: CGPoint(x: plot.maxX, y: y))
                ctx.stroke(gPath, with: .color(Color.white.opacity(0.055)), lineWidth: 1)
                ctx.draw(
                    Text(PriceFormatter.format(price))
                        .font(.system(size: 10, weight: .medium, design: .monospaced))
                        .foregroundStyle(Color(hex: 0x64748B)),
                    at: CGPoint(x: plot.maxX + 8, y: y),
                    anchor: .leading
                )
            }

            // Focus vertical beam (entry / touch moment)
            if let focusMs = focusTimeMs, focusMs > 0 {
                let focusSec = focusMs / 1000.0
                if let focusIdx = visible.indices.min(by: { abs(visible[$0].time - focusSec) < abs(visible[$1].time - focusSec) }) {
                    let fx = floor(xFor(focusIdx)) + 0.5
                    var beam = Path()
                    beam.move(to: CGPoint(x: fx, y: plot.minY))
                    beam.addLine(to: CGPoint(x: fx, y: plot.maxY))
                    ctx.stroke(beam, with: .color(glow.opacity(0.45)), style: StrokeStyle(lineWidth: 1.2, dash: [4, 3]))
                }
            }

            // Volume micro-bars
            let maxVol = visible.map(\.volume).max() ?? 0
            if maxVol > 0 {
                let volH = plot.height * 0.14
                for (i, bar) in visible.enumerated() {
                    let h = max(1, CGFloat(bar.volume / maxVol) * volH)
                    let x = xFor(i) - bodyW * 0.5
                    let col = bar.isBullish ? Color(hex: 0x10B981).opacity(0.18) : Color(hex: 0xF43F5E).opacity(0.18)
                    ctx.fill(Path(CGRect(x: x, y: plot.maxY - h, width: bodyW, height: h)), with: .color(col))
                }
            }

            // Candlesticks
            let bullCol = Color(hex: 0x10B981)
            let bearCol = Color(hex: 0xF43F5E)
            for (i, bar) in visible.enumerated() {
                let cx = floor(xFor(i)) + 0.5
                let yH = yFor(bar.high)
                let yL = yFor(bar.low)
                let yO = yFor(bar.open)
                let yC = yFor(bar.close)
                let col = bar.isBullish ? bullCol : bearCol

                var wick = Path()
                wick.move(to: CGPoint(x: cx, y: yH))
                wick.addLine(to: CGPoint(x: cx, y: yL))
                ctx.stroke(wick, with: .color(col), lineWidth: 1.1)

                let rect = CGRect(
                    x: cx - bodyW * 0.5,
                    y: min(yO, yC),
                    width: bodyW,
                    height: max(1.2, abs(yC - yO))
                )
                ctx.fill(Path(rect), with: .color(col))
            }

            // Helper to draw horizontal level guide + pill on right axis
            func drawLevel(_ price: Double, label: String, color: Color, dashed: Bool) {
                let y = floor(yFor(price)) + 0.5
                guard y >= plot.minY && y <= plot.maxY else { return }
                var lp = Path()
                lp.move(to: CGPoint(x: plot.minX, y: y))
                lp.addLine(to: CGPoint(x: plot.maxX, y: y))
                let style = dashed ? StrokeStyle(lineWidth: 1.25, dash: [5, 4]) : StrokeStyle(lineWidth: 1.35)
                ctx.stroke(lp, with: .color(color.opacity(0.90)), style: style)

                let tagRect = CGRect(x: plot.maxX + 4, y: y - 9, width: axisW - 8, height: 18)
                ctx.fill(Path(roundedRect: tagRect, cornerRadius: 4), with: .color(color))
                ctx.draw(
                    Text(PriceFormatter.format(price))
                        .font(.system(size: 9.5, weight: .bold, design: .monospaced))
                        .foregroundStyle(.white),
                    at: CGPoint(x: tagRect.midX, y: tagRect.midY)
                )

                let leftTag = "\(label) \(PriceFormatter.format(price))"
                let lw = CGFloat(leftTag.count) * 6.4 + 14
                let lRect = CGRect(x: plot.minX + 6, y: max(plot.minY + 2, y - 19), width: lw, height: 16)
                ctx.fill(Path(roundedRect: lRect, cornerRadius: 4), with: .color(Color(hex: 0x0B1018).opacity(0.88)))
                ctx.stroke(Path(roundedRect: lRect, cornerRadius: 4), with: .color(color.opacity(0.65)), lineWidth: 0.8)
                ctx.draw(
                    Text(leftTag)
                        .font(.system(size: 9.5, weight: .semibold, design: .monospaced))
                        .foregroundStyle(color),
                    at: CGPoint(x: lRect.midX, y: lRect.midY)
                )
            }

            if let tp = targetPrice, tp > 0 {
                drawLevel(tp, label: "目标止盈", color: Color(hex: 0x10B981), dashed: true)
            }
            if let ref = referencePrice, ref > 0 {
                drawLevel(ref, label: referenceLabel ?? "参考位", color: glow, dashed: false)
            }

            // Bottom time axis ticks (4 evenly spaced timestamps)
            let tickIndices = [0, n / 3, (2 * n) / 3, n - 1]
            for idx in Set(tickIndices).sorted() where idx >= 0 && idx < n {
                let x = xFor(idx)
                let label = PriceFormatter.shanghaiShort(ms: visible[idx].time * 1000.0)
                ctx.draw(
                    Text(label)
                        .font(.system(size: 9.5, design: .monospaced))
                        .foregroundStyle(Color(hex: 0x64748B)),
                    at: CGPoint(x: min(max(x, plot.minX + 36), plot.maxX - 36), y: plot.maxY + 12)
                )
            }
        }
    }

    private func fetchCandles() async {
        loading = true
        loadError = nil
        defer { loading = false }
        let nowMs = Int64(Date().timeIntervalSince1970 * 1000.0)
        let stepMs = Int64(period.seconds * 1000.0)
        let anchorEndMs: Int64 = {
            if let fm = focusTimeMs, fm > 0 {
                // Keep 36 bars after the trigger moment (up to live now) so fast post-entry moves are fully visible
                return min(nowMs, Int64(fm) + 42 * stepMs)
            }
            return nowMs
        }()
        let startMs = max(0, anchorEndMs - 120 * stepMs)

        let fetched = await MonitorAPI.shared.fetchOkxHistoricalCandles(
            instId: symbol,
            period: period,
            startMs: startMs,
            endMs: anchorEndMs,
            maxPages: 2
        )
        if !fetched.isEmpty {
            candles = fetched
            return
        }
        // Fallback to local backend candle endpoint
        if let local: MondayCandlesPayload = try? await MonitorAPI.shared.get(
            "/api/monday-fib/candles",
            query: [
                URLQueryItem(name: "symbol", value: symbol),
                URLQueryItem(name: "period", value: period.rawValue),
                URLQueryItem(name: "wait_ms", value: "1200"),
            ],
            timeout: 4
        ), !local.candles.isEmpty {
            candles = local.candles
            return
        }
        if candles.isEmpty {
            loadError = "暂未拉取到 \(PriceFormatter.shortSymbol(symbol)) K 线"
        }
    }
}

// MARK: - Full-Screen macOS Global Alarm Response Desk (Supports BOTH LIVE Open & Market-Wide 1.618 Resonance)

/// 100% full-screen macOS emergency trading command desk.
/// Implements Stitch screens `8be9f596613b41fdb6b03d5d6beb4ec8`, `5479f708528648eeaf601842565e459a`,
/// and `e66e98ea94dd4a4db00167ea0949351c` (`GEMINI_3_8_FLASH`) with 1:1 parity to web `spike-alarm.css` / `spike-alarm.js`.
struct GlobalSpikeAlarmOverlay: View {
    var store: WorkspaceStore
    let palette: TerminalPalette

    @State private var coinFilter: GlobalSpikeCoinFilter = .all
    @State private var coinSort: GlobalSpikeCoinSort = .latest
    @State private var focusedResonanceSymbol: String? = nil
    @State private var tier1Shown: Bool = false
    @State private var tier2Shown: Bool = false
    @State private var tier3Shown: Bool = false
    @State private var tier4Shown: Bool = false
    @Namespace private var filterNS

    private var controller: GlobalSpikeAlarmController { store.globalSpikeAlarm }

    var body: some View {
        if let selection = controller.effectiveSelection {
            let isPositiveTone: Bool = {
                switch selection {
                case .liveOpen(let id):
                    return controller.liveOpenAlerts.first(where: { $0.id == id })?.isLong ?? true
                case .resonance(let id):
                    return controller.activeAlerts.first(where: { $0.id == id })?.isLower ?? true
                }
            }()
            let accent = isPositiveTone ? Color(hex: 0x10B981) : Color(hex: 0xF43F5E)
            let glow = isPositiveTone ? Color(hex: 0x34D399) : Color(hex: 0xFB7185)
            // Downward particle flow for 急跌 (lower resonance) and 做空 (live short); upward for 急涨 / 做多
            let downwardFlow: Bool = {
                switch selection {
                case .liveOpen(let id):
                    return !(controller.liveOpenAlerts.first(where: { $0.id == id })?.isLong ?? false)
                case .resonance(let id):
                    return controller.activeAlerts.first(where: { $0.id == id })?.isLower ?? true
                }
            }()

            ZStack {
                FullscreenAlarmFXBackground(
                    accent: accent,
                    glow: glow,
                    downward: downwardFlow,
                    surgeNonce: controller.fxSurgeNonce
                )

                VStack(spacing: 12) {
                    // Tier 1: Command Header + Multi-Alert Queue Switcher
                    VStack(spacing: 8) {
                        switch selection {
                        case .liveOpen(let id):
                            if let liveAlert = controller.liveOpenAlerts.first(where: { $0.id == id }) {
                                liveHeaderSection(alert: liveAlert, accent: accent, glow: glow)
                            }
                        case .resonance(let id):
                            if let resAlert = controller.activeAlerts.first(where: { $0.id == id }) {
                                let facts = GlobalSpikeDeskFacts.compute(for: resAlert)
                                resonanceHeaderSection(alert: resAlert, facts: facts, accent: accent, glow: glow)
                            }
                        }

                        if controller.totalActiveCount > 1 {
                            unifiedQueueStrip(current: selection)
                        }
                    }
                    .staggeredEntrance(visible: tier1Shown)

                    // Tier 2: Full-Width 5-Column Dark Glass KPI Telemetry Strip
                    Group {
                        switch selection {
                        case .liveOpen(let id):
                            if let liveAlert = controller.liveOpenAlerts.first(where: { $0.id == id }) {
                                liveKPIStrip(alert: liveAlert, accent: accent, glow: glow)
                            }
                        case .resonance(let id):
                            if let resAlert = controller.activeAlerts.first(where: { $0.id == id }) {
                                let facts = GlobalSpikeDeskFacts.compute(for: resAlert)
                                resonanceKPIStrip(facts: facts, glow: glow)
                            }
                        }
                    }
                    .staggeredEntrance(visible: tier2Shown)

                    // Tier 3: Full-Height 2-Column Split Main Stage (Left 66% K-Line Stage + Right 34% Strategy/Coins)
                    Group {
                        switch selection {
                        case .liveOpen(let id):
                            if let liveAlert = controller.liveOpenAlerts.first(where: { $0.id == id }) {
                                liveMainWorkspace(alert: liveAlert, accent: accent, glow: glow)
                            }
                        case .resonance(let id):
                            if let resAlert = controller.activeAlerts.first(where: { $0.id == id }) {
                                let facts = GlobalSpikeDeskFacts.compute(for: resAlert)
                                resonanceMainWorkspace(alert: resAlert, facts: facts, accent: accent, glow: glow)
                            }
                        }
                    }
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .staggeredEntrance(visible: tier3Shown)

                    // Tier 4: Bottom Full-Width Action Dock
                    Group {
                        switch selection {
                        case .liveOpen(let id):
                            if let liveAlert = controller.liveOpenAlerts.first(where: { $0.id == id }) {
                                liveFooterDock(alert: liveAlert, accent: accent, glow: glow)
                            }
                        case .resonance(let id):
                            if let resAlert = controller.activeAlerts.first(where: { $0.id == id }) {
                                resonanceFooterDock(alert: resAlert, accent: accent, glow: glow)
                            }
                        }
                    }
                    .staggeredEntrance(visible: tier4Shown)
                }
                .padding(.horizontal, 28)
                .padding(.top, 22)
                .padding(.bottom, 20)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .preferredColorScheme(.dark)
            .onAppear {
                runStaggeredEntrance()
            }
        }
    }

    private func runStaggeredEntrance() {
        if AppMotion.prefersReducedMotion {
            tier1Shown = true; tier2Shown = true; tier3Shown = true; tier4Shown = true
            return
        }
        tier1Shown = false; tier2Shown = false; tier3Shown = false; tier4Shown = false
        let spring = Animation.spring(response: 0.52, dampingFraction: 0.84)
        withAnimation(spring) { tier1Shown = true }
        withAnimation(spring.delay(0.07)) { tier2Shown = true }
        withAnimation(spring.delay(0.14)) { tier3Shown = true }
        withAnimation(spring.delay(0.21)) { tier4Shown = true }
    }

    // MARK: - Unified Multi-Alert Queue Strip (Resonance + LIVE Open Together)

    private func unifiedQueueStrip(current: GlobalAlarmDisplaySelection) -> some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                Text("待确认队列 (\(controller.totalActiveCount))")
                    .font(.system(size: 11, weight: .semibold))
                    .foregroundStyle(Color(hex: 0x8B98AB))

                ForEach(controller.liveOpenAlerts) { item in
                    let isSel = (current == .liveOpen(item.id))
                    let tint = item.isLong ? Color(hex: 0x34D399) : Color(hex: 0xFB7185)
                    Button {
                        withAnimation(AppMotion.snappy) { controller.selectLiveOpen(id: item.id) }
                    } label: {
                        HStack(spacing: 5) {
                            Circle().fill(tint).frame(width: 6, height: 6)
                            Text("LIVE · \(item.shortSymbol) \(item.isLong ? "多" : "空") (\(item.trackCount)轨)\(item.isTest ? " [测]" : "")")
                                .font(.system(size: 11, weight: isSel ? .bold : .medium, design: .monospaced))
                                .foregroundStyle(isSel ? .white : Color(hex: 0x94A3B8))
                        }
                        .padding(.horizontal, 11)
                        .padding(.vertical, 5)
                        .background(isSel ? tint.opacity(0.22) : Color(hex: 0x0C121C).opacity(0.85))
                        .overlay(Capsule().stroke(isSel ? tint : Color.white.opacity(0.14), lineWidth: 1))
                        .clipShape(Capsule())
                    }
                    .buttonStyle(.plain)
                }

                ForEach(controller.activeAlerts) { item in
                    let isSel = (current == .resonance(item.id))
                    let tint = item.isLower ? Color(hex: 0x34D399) : Color(hex: 0xFB7185)
                    Button {
                        withAnimation(AppMotion.snappy) { controller.selectAlert(id: item.id) }
                    } label: {
                        HStack(spacing: 5) {
                            Circle().fill(tint).frame(width: 6, height: 6)
                            Text("共振 #\(item.id) \(item.isLower ? "下轨" : "上轨") \(item.n)币\(item.isTest ? " [测]" : "")")
                                .font(.system(size: 11, weight: isSel ? .bold : .medium, design: .monospaced))
                                .foregroundStyle(isSel ? .white : Color(hex: 0x94A3B8))
                        }
                        .padding(.horizontal, 11)
                        .padding(.vertical, 5)
                        .background(isSel ? tint.opacity(0.22) : Color(hex: 0x0C121C).opacity(0.85))
                        .overlay(Capsule().stroke(isSel ? tint : Color.white.opacity(0.14), lineWidth: 1))
                        .clipShape(Capsule())
                    }
                    .buttonStyle(.plain)
                }
            }
        }
    }

    // MARK: - LIVE Paper Strategy Open Desk

    private func liveHeaderSection(alert: LivePaperOpenAlert, accent: Color, glow: Color) -> some View {
        HStack(spacing: 14) {
            RadarDirectionBadge(
                iconName: alert.isLong ? "arrow.up.right" : "arrow.down.right",
                accent: accent,
                glow: glow
            )

            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 9) {
                    Text("LIVE 模拟开仓 · \(alert.isLong ? "做多" : "做空") · \(alert.shortSymbol)")
                        .font(.system(size: 23, weight: .heavy))
                        .foregroundStyle(.white)

                    HStack(spacing: 5) {
                        Circle().fill(glow).frame(width: 7, height: 7).shadow(color: glow, radius: 6)
                        Text("\(alert.trackCount) 轨共振")
                            .font(.system(size: 11, weight: .bold, design: .monospaced))
                            .foregroundStyle(glow)
                    }
                    .padding(.horizontal, 9)
                    .padding(.vertical, 3.5)
                    .background(accent.opacity(0.20))
                    .overlay(Capsule().stroke(glow.opacity(0.55), lineWidth: 1))
                    .clipShape(Capsule())

                    if alert.isTest {
                        Text("本地测试预览")
                            .font(.system(size: 10.5, weight: .bold))
                            .foregroundStyle(Color(hex: 0xFBBF24))
                            .padding(.horizontal, 8)
                            .padding(.vertical, 3)
                            .background(Color(hex: 0xFBBF24).opacity(0.16))
                            .overlay(Capsule().stroke(Color(hex: 0xFBBF24).opacity(0.5), lineWidth: 1))
                            .clipShape(Capsule())
                    }
                }

                HStack(spacing: 8) {
                    Text("开仓时刻 \(PriceFormatter.shanghaiShort(ms: alert.fillMs)) UTC+8")
                        .font(.system(size: 12, weight: .semibold, design: .monospaced))
                        .foregroundStyle(Color(hex: 0xD7E2EE))
                    Text("·").foregroundStyle(Color(hex: 0x5C697B))
                    Text(alert.tracks.map(\.shortTrackName).joined(separator: " / "))
                        .font(.system(size: 11.5, weight: .medium, design: .monospaced))
                        .foregroundStyle(glow)
                        .lineLimit(1)
                }
            }

            Spacer(minLength: 12)

            // 1Hz Live Elapsed Timer Pill
            TimelineView(.periodic(from: .now, by: 1.0)) { timeline in
                let elapsedSec = max(0, Int((timeline.date.timeIntervalSince1970 * 1000.0 - alert.createdMs) / 1000.0))
                let goldTotal = 180.0 // 3-minute golden execution window
                let remSec = max(0, Int(goldTotal) - elapsedSec)
                let progress = min(1.0, max(0.0, Double(remSec) / goldTotal))
                let mm = (remSec > 0 ? remSec : elapsedSec) / 60
                let ss = (remSec > 0 ? remSec : elapsedSec) % 60

                HStack(spacing: 10) {
                    ZStack {
                        Circle().stroke(Color.white.opacity(0.12), lineWidth: 2.8)
                        Circle()
                            .trim(from: 0, to: remSec > 0 ? progress : 1.0)
                            .stroke(remSec > 0 ? glow : Color(hex: 0x64748B), style: StrokeStyle(lineWidth: 2.8, lineCap: .round))
                            .rotationEffect(.degrees(-90))
                        Image(systemName: "bolt.fill")
                            .font(.system(size: 10, weight: .bold))
                            .foregroundStyle(remSec > 0 ? glow : Color(hex: 0x64748B))
                    }
                    .frame(width: 30, height: 30)

                    VStack(alignment: .trailing, spacing: 1) {
                        Text(String(format: "%02d:%02d", mm, ss))
                            .font(.system(size: 15, weight: .bold, design: .monospaced))
                            .monospacedDigit()
                            .contentTransition(.numericText())
                            .foregroundStyle(.white)
                        Text(remSec > 0 ? "黄金窗口倒计时" : "触发已过")
                            .font(.system(size: 10, weight: .medium))
                            .foregroundStyle(remSec > 0 ? glow : Color(hex: 0x8B98AB))
                    }
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 8)
                .background(Color(hex: 0x0F1621).opacity(0.90))
                .overlay(Capsule().stroke(Color.white.opacity(0.10), lineWidth: 1))
                .clipShape(Capsule())
            }
        }
    }

    private func liveKPIStrip(alert: LivePaperOpenAlert, accent: Color, glow: Color) -> some View {
        let targetSub = alert.expectedTargetPct.map { String(format: "预期空间 %+.2f%%", $0) } ?? "按策略规则退出"
        return HStack(spacing: 0) {
            darkMetricCell(
                label: "方向与共振",
                value: "\(alert.isLong ? "做多" : "做空") · \(alert.trackCount) 轨",
                valueColor: glow,
                sub: alert.trackCount >= 4 ? "高规格全轨共振" : "模拟实单触发"
            )
            darkMetricDivider()
            darkMetricCell(
                label: "开仓参考价",
                value: PriceFormatter.format(alert.entryPrice),
                valueColor: .white,
                sub: "\(alert.shortSymbol) 永续"
            )
            darkMetricDivider()
            darkMetricCell(
                label: "目标止盈参考",
                value: alert.targetPrice.map { PriceFormatter.format($0) } ?? "—",
                valueColor: Color(hex: 0x34D399),
                sub: targetSub
            )
            darkMetricDivider()
            darkMetricCell(
                label: "5m 收盘评分",
                value: alert.score.map { String(format: "%.4f", $0) } ?? "—",
                valueColor: Color(hex: 0xFBBF24),
                sub: "周一 1.618 信号"
            )
            darkMetricDivider()
            darkMetricCell(
                label: "兜底止损参考",
                value: alert.stopPrice.map { PriceFormatter.format($0) } ?? "—",
                valueColor: Color(hex: 0xFB7185),
                sub: "模拟记账 · 实盘手动"
            )
        }
        .padding(.vertical, 10)
        .background(Color(hex: 0x0D131D).opacity(0.90))
        .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).stroke(Color.white.opacity(0.09), lineWidth: 1))
        .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
    }

    private func liveMainWorkspace(alert: LivePaperOpenAlert, accent: Color, glow: Color) -> some View {
        HStack(spacing: 14) {
            AlarmFullscreenChartStage(
                symbol: alert.symbol,
                accent: accent,
                glow: glow,
                referencePrice: alert.entryPrice,
                referenceLabel: alert.isLong ? "开多参考" : "开空参考",
                targetPrice: alert.targetPrice,
                focusTimeMs: alert.fillMs,
                badgeText: alert.expectedTargetPct.map { String(format: "目标 %+.2f%%", $0) },
                initialPeriod: .m5
            )
            .frame(maxWidth: .infinity, maxHeight: .infinity)

            // Right 34%: Opened live strategy tracks breakdown
            VStack(spacing: 0) {
                HStack {
                    Text("同步开仓策略轨")
                        .font(.system(size: 13.5, weight: .bold))
                        .foregroundStyle(.white)
                    Text("\(alert.trackCount)")
                        .font(.system(size: 11, weight: .bold, design: .monospaced))
                        .foregroundStyle(glow)
                        .padding(.horizontal, 7)
                        .padding(.vertical, 2)
                        .background(accent.opacity(0.20))
                        .clipShape(Capsule())
                    Spacer()
                    Text("点击直达模拟账户")
                        .font(.system(size: 10.5))
                        .foregroundStyle(Color(hex: 0x8B98AB))
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 11)
                .overlay(alignment: .bottom) { Rectangle().fill(Color.white.opacity(0.07)).frame(height: 1) }

                ScrollView {
                    LazyVStack(spacing: 8) {
                        ForEach(alert.tracks) { leg in
                            let tpPct = leg.target.map { ($0 - leg.entry) * Double(alert.side) / max(1e-9, leg.entry) * 100.0 }
                            Button {
                                openLiveTrackInMainTerminal(trackName: leg.trackName, alert: alert, period: .m5)
                            } label: {
                                VStack(alignment: .leading, spacing: 6) {
                                    HStack {
                                        HStack(spacing: 6) {
                                            Image(systemName: "checkmark.circle.fill")
                                                .font(.system(size: 12))
                                                .foregroundStyle(glow)
                                            Text(leg.trackName)
                                                .font(.system(size: 13, weight: .bold, design: .monospaced))
                                                .foregroundStyle(.white)
                                        }
                                        Spacer()
                                        if let pnl = leg.pnl, leg.stage == "closed" {
                                            Text(String(format: "已平 %+.2fU", pnl))
                                                .font(.system(size: 11, weight: .bold, design: .monospaced))
                                                .foregroundStyle(pnl >= 0 ? Color(hex: 0x34D399) : Color(hex: 0xFB7185))
                                        } else if let notional = leg.notional, notional > 0 {
                                            Text(String(format: "名义 %.0fU", notional))
                                                .font(.system(size: 10.5, weight: .medium, design: .monospaced))
                                                .foregroundStyle(Color(hex: 0x94A3B8))
                                        }
                                    }

                                    HStack(spacing: 12) {
                                        VStack(alignment: .leading, spacing: 2) {
                                            Text("开仓")
                                                .font(.system(size: 9.5))
                                                .foregroundStyle(Color(hex: 0x64748B))
                                            Text(PriceFormatter.format(leg.entry))
                                                .font(.system(size: 11.5, weight: .semibold, design: .monospaced))
                                                .foregroundStyle(Color(hex: 0xE2E8F0))
                                        }
                                        if let tp = leg.target {
                                            VStack(alignment: .leading, spacing: 2) {
                                                Text(tpPct.map { String(format: "目标 (%+.1f%%)", $0) } ?? "目标")
                                                    .font(.system(size: 9.5))
                                                    .foregroundStyle(Color(hex: 0x64748B))
                                                Text(PriceFormatter.format(tp))
                                                    .font(.system(size: 11.5, weight: .semibold, design: .monospaced))
                                                    .foregroundStyle(Color(hex: 0x34D399))
                                            }
                                        }
                                        if let sl = leg.stop {
                                            VStack(alignment: .leading, spacing: 2) {
                                                Text("止损")
                                                    .font(.system(size: 9.5))
                                                    .foregroundStyle(Color(hex: 0x64748B))
                                                Text(PriceFormatter.format(sl))
                                                    .font(.system(size: 11.5, weight: .semibold, design: .monospaced))
                                                    .foregroundStyle(Color(hex: 0xFB7185))
                                            }
                                        }
                                        Spacer()
                                        Image(systemName: "chevron.right")
                                            .font(.system(size: 10.5, weight: .semibold))
                                            .foregroundStyle(Color(hex: 0x64748B))
                                    }
                                }
                                .padding(12)
                                .background(Color.white.opacity(0.04))
                                .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(accent.opacity(0.28), lineWidth: 1))
                                .clipShape(RoundedRectangle(cornerRadius: 11, style: .continuous))
                                .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                        }
                    }
                    .padding(12)
                }
            }
            .frame(width: 380)
            .background(Color(hex: 0x0B1018).opacity(0.94))
            .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).stroke(Color.white.opacity(0.09), lineWidth: 1))
            .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
        }
    }

    private func liveFooterDock(alert: LivePaperOpenAlert, accent: Color, glow: Color) -> some View {
        HStack(spacing: 12) {
            soundToggleCircleButton(accent: accent, glow: glow)

            Button {
                jumpLiveToMainTerminal(alert: alert, period: .m5, acknowledge: true)
            } label: {
                HStack(spacing: 8) {
                    Image(systemName: "chart.xyaxis.line")
                        .font(.system(size: 14, weight: .bold))
                    Text("立即切到 \(alert.shortSymbol) 5m 实盘图（并确认）")
                        .font(.system(size: 15, weight: .heavy))
                }
                .foregroundStyle(alert.isLong ? Color(hex: 0x031910) : .white)
                .frame(maxWidth: .infinity)
                .frame(height: 48)
                .background(LinearGradient(colors: [accent, glow], startPoint: .leading, endPoint: .trailing))
                .clipShape(Capsule())
                .shadow(color: accent.opacity(0.45), radius: 18, y: 4)
            }
            .buttonStyle(TactileButtonStyle())

            Button {
                jumpLiveToMainTerminal(alert: alert, period: .m1, acknowledge: true)
            } label: {
                Text("1m 细部 ↗")
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundStyle(.white)
                    .padding(.horizontal, 16)
                    .frame(height: 48)
                    .background(Color(hex: 0x141C28).opacity(0.94))
                    .overlay(Capsule().stroke(Color.white.opacity(0.15), lineWidth: 1))
                    .clipShape(Capsule())
            }
            .buttonStyle(TactileButtonStyle())

            Button {
                withAnimation(AppMotion.sheet) { controller.minimize() }
            } label: {
                Text("暂藏 (Esc)")
                    .font(.system(size: 12.5, weight: .medium))
                    .foregroundStyle(Color(hex: 0x94A3B8))
                    .padding(.horizontal, 14)
                    .frame(height: 48)
                    .background(Color.white.opacity(0.05))
                    .overlay(Capsule().stroke(Color.white.opacity(0.10), lineWidth: 1))
                    .clipShape(Capsule())
            }
            .buttonStyle(TactileButtonStyle())

            Button {
                controller.acknowledgeLiveOpen(id: alert.id)
            } label: {
                Text("知道了")
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundStyle(.white)
                    .padding(.horizontal, 18)
                    .frame(height: 48)
                    .background(Color.white.opacity(0.10))
                    .overlay(Capsule().stroke(Color.white.opacity(0.18), lineWidth: 1))
                    .clipShape(Capsule())
            }
            .buttonStyle(TactileButtonStyle())
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
        .background(Color(hex: 0x070B12).opacity(0.95))
        .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).stroke(Color.white.opacity(0.09), lineWidth: 1))
        .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
    }

    // MARK: - Market-Wide 1.618 Spike Resonance Fullscreen Desk

    private func resonanceHeaderSection(alert: GlobalSpikeAlert, facts: GlobalSpikeDeskFacts, accent: Color, glow: Color) -> some View {
        HStack(spacing: 14) {
            RadarDirectionBadge(
                iconName: alert.isLower ? "arrow.down.right" : "arrow.up.right",
                accent: accent,
                glow: glow
            )

            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 9) {
                    Text(alert.isLower ? "全市场下轨 1.618 插针共振" : "全市场上轨 1.618 插针共振")
                        .font(.system(size: 23, weight: .heavy))
                        .foregroundStyle(.white)

                    HStack(spacing: 5) {
                        Circle().fill(glow).frame(width: 7, height: 7).shadow(color: glow, radius: 6)
                        Text("LIVE")
                            .font(.system(size: 10.5, weight: .bold, design: .monospaced))
                            .foregroundStyle(glow)
                    }
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3)
                    .background(accent.opacity(0.18))
                    .overlay(Capsule().stroke(glow.opacity(0.55), lineWidth: 1))
                    .clipShape(Capsule())

                    if alert.isTest {
                        Text("测试")
                            .font(.system(size: 10.5, weight: .bold))
                            .foregroundStyle(Color(hex: 0xFBBF24))
                            .padding(.horizontal, 8)
                            .padding(.vertical, 3)
                            .background(Color(hex: 0xFBBF24).opacity(0.16))
                            .overlay(Capsule().stroke(Color(hex: 0xFBBF24).opacity(0.5), lineWidth: 1))
                            .clipShape(Capsule())
                    }
                }

                HStack(spacing: 8) {
                    Text("触发 \(PriceFormatter.shanghaiShort(ms: alert.createdMs)) UTC+8")
                        .font(.system(size: 12, weight: .semibold, design: .monospaced))
                        .foregroundStyle(Color(hex: 0xD7E2EE))
                    Text("·").foregroundStyle(Color(hex: 0x5C697B))
                    Text("起跳 \(alert.effectiveTriggerN) 币 · 当前共 \(facts.totalCount) 币 · 30m 观察窗口")
                        .font(.system(size: 11.5, weight: .medium))
                        .foregroundStyle(glow)
                }
            }

            Spacer(minLength: 12)

            TimelineView(.periodic(from: .now, by: 1.0)) { _ in
                let nowMs = controller.estimatedServerNowMs
                let remMs = max(0, facts.windowEndMs - nowMs)
                let progress = min(1.0, max(0.0, remMs / facts.windowTotalMs))
                let remSec = Int(remMs / 1000.0)
                let mm = remSec / 60
                let ss = remSec % 60

                HStack(spacing: 10) {
                    ZStack {
                        Circle().stroke(Color.white.opacity(0.12), lineWidth: 2.8)
                        Circle()
                            .trim(from: 0, to: progress)
                            .stroke(glow, style: StrokeStyle(lineWidth: 2.8, lineCap: .round))
                            .rotationEffect(.degrees(-90))
                        Image(systemName: "timer")
                            .font(.system(size: 10.5, weight: .bold))
                            .foregroundStyle(glow)
                    }
                    .frame(width: 30, height: 30)

                    VStack(alignment: .trailing, spacing: 1) {
                        Text(remSec > 0 ? String(format: "%02d:%02d", mm, ss) : "已结窗")
                            .font(.system(size: 15, weight: .bold, design: .monospaced))
                            .monospacedDigit()
                            .contentTransition(.numericText())
                            .foregroundStyle(remSec > 0 ? .white : Color(hex: 0x8B98AB))
                        Text("观察剩余")
                            .font(.system(size: 10, weight: .medium))
                            .foregroundStyle(Color(hex: 0x8B98AB))
                    }
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 8)
                .background(Color(hex: 0x0F1621).opacity(0.90))
                .overlay(Capsule().stroke(Color.white.opacity(0.10), lineWidth: 1))
                .clipShape(Capsule())
            }
        }
    }

    private func resonanceKPIStrip(facts: GlobalSpikeDeskFacts, glow: Color) -> some View {
        HStack(spacing: 0) {
            darkMetricCell(label: "总触及", value: "\(facts.totalCount) 币", valueColor: .white, sub: "仍在轨外 \(facts.outsideCount) 币")
            darkMetricDivider()
            darkMetricCell(label: "窗口新增", value: "+\(facts.laterCount)", valueColor: glow, sub: facts.medianDepthPct.map { String(format: "中位深 %.2f%%", $0) } ?? "实时追踪")
            darkMetricDivider()
            darkMetricCell(
                label: "BTC 对照",
                value: facts.btcMovePct.map { String(format: "%+.2f%%", $0) } ?? "—",
                valueColor: (facts.btcMovePct ?? 0) >= 0 ? Color(hex: 0x34D399) : Color(hex: 0xFB7185),
                sub: facts.btcNow.map { PriceFormatter.format($0) } ?? "—"
            )
            darkMetricDivider()
            darkMetricCell(
                label: "ETH 对照",
                value: facts.ethMovePct.map { String(format: "%+.2f%%", $0) } ?? "—",
                valueColor: (facts.ethMovePct ?? 0) >= 0 ? Color(hex: 0x34D399) : Color(hex: 0xFB7185),
                sub: facts.ethNow.map { PriceFormatter.format($0) } ?? "—"
            )
            darkMetricDivider()
            darkMetricCell(
                label: "模拟盘开仓",
                value: "\(facts.paperOpenedTotal) 单",
                valueColor: facts.paperOpenedTotal > 0 ? glow : Color(hex: 0x94A3B8),
                sub: facts.paperTracks.filter { $0.opened > 0 }.map { "\($0.track.replacingOccurrences(of: "live-", with: "")):\($0.opened)" }.joined(separator: " ")
            )
        }
        .padding(.vertical, 10)
        .background(Color(hex: 0x0D131D).opacity(0.90))
        .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).stroke(Color.white.opacity(0.09), lineWidth: 1))
        .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
    }

    private func resonanceMainWorkspace(alert: GlobalSpikeAlert, facts: GlobalSpikeDeskFacts, accent: Color, glow: Color) -> some View {
        let filtered: [GlobalSpikeCoinFlowRow] = {
            var arr = facts.flow
            switch coinFilter {
            case .all: break
            case .newOnly: arr = arr.filter(\.isLater)
            case .outsideOnly: arr = arr.filter { $0.isOutside == true }
            }
            switch coinSort {
            case .latest:
                arr.sort { $0.observedMs != $1.observedMs ? $0.observedMs > $1.observedMs : $0.symbol < $1.symbol }
            case .depth:
                arr.sort { ($0.depthPct ?? -999) > ($1.depthPct ?? -999) }
            case .name:
                arr.sort { $0.symbol < $1.symbol }
            }
            return arr
        }()

        let activeSym: String = {
            if let sel = focusedResonanceSymbol, !sel.hasPrefix("TEST") { return sel }
            if let firstReal = filtered.first(where: { !$0.symbol.hasPrefix("TEST") })?.symbol { return firstReal }
            return "BTC-USDT-SWAP"
        }()
        let activeRow = facts.flow.first(where: { $0.symbol == activeSym })
        let activeBadge: String? = {
            if let r = activeRow, let d = r.depthPct {
                return String(format: "%@ %.2f%%", r.isOutside == true ? "轨外" : "已收回", abs(d))
            }
            return activeSym == "BTC-USDT-SWAP" || activeSym == "ETH-USDT-SWAP" ? "大盘对照" : nil
        }()

        return HStack(spacing: 14) {
            AlarmFullscreenChartStage(
                symbol: activeSym,
                accent: accent,
                glow: glow,
                referencePrice: activeRow?.level,
                referenceLabel: alert.isLower ? "下 1.618" : "上 1.618",
                targetPrice: nil,
                focusTimeMs: activeRow?.observedMs ?? alert.lastMs,
                badgeText: activeBadge,
                initialPeriod: .m5
            )
            .frame(maxWidth: .infinity, maxHeight: .infinity)

            // Right 34%: Touch Coin Sheet (1:1 parity with web .sa-coins-sheet)
            VStack(spacing: 0) {
                HStack(spacing: 6) {
                    Text("全部触及币种")
                        .font(.system(size: 13.5, weight: .bold))
                        .foregroundStyle(.white)
                    Text("\(facts.totalCount)")
                        .font(.system(size: 11, weight: .bold, design: .monospaced))
                        .foregroundStyle(glow)
                        .padding(.horizontal, 7)
                        .padding(.vertical, 2)
                        .background(accent.opacity(0.20))
                        .clipShape(Capsule())
                    Spacer()
                    ForEach(["BTC-USDT-SWAP", "ETH-USDT-SWAP"], id: \.self) { bench in
                        let sel = (activeSym == bench)
                        Button {
                            focusedResonanceSymbol = bench
                        } label: {
                            Text(PriceFormatter.shortSymbol(bench))
                                .font(.system(size: 10.5, weight: .bold, design: .monospaced))
                                .foregroundStyle(sel ? .white : Color(hex: 0x94A3B8))
                                .padding(.horizontal, 7)
                                .padding(.vertical, 3)
                                .background(sel ? accent.opacity(0.25) : Color.white.opacity(0.05))
                                .overlay(RoundedRectangle(cornerRadius: 6).stroke(sel ? glow.opacity(0.65) : Color.white.opacity(0.10), lineWidth: 0.9))
                                .clipShape(RoundedRectangle(cornerRadius: 6))
                        }
                        .buttonStyle(.plain)
                    }
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 10)
                .overlay(alignment: .bottom) { Rectangle().fill(Color.white.opacity(0.06)).frame(height: 1) }

                HStack(spacing: 6) {
                    HStack(spacing: 3) {
                        darkFilterPill(.all, count: facts.flow.count, accent: accent, glow: glow)
                        darkFilterPill(.newOnly, count: facts.flow.filter(\.isLater).count, accent: accent, glow: glow)
                        darkFilterPill(.outsideOnly, count: facts.outsideCount, accent: accent, glow: glow)
                    }
                    Spacer()
                    Button {
                        withAnimation(AppMotion.snappy) { coinSort = coinSort.next }
                    } label: {
                        HStack(spacing: 3) {
                            Text("⇅").foregroundStyle(glow)
                            Text(coinSort.rawValue)
                        }
                        .font(.system(size: 10.5, weight: .medium))
                        .foregroundStyle(Color(hex: 0xCBD5E1))
                        .padding(.horizontal, 9)
                        .padding(.vertical, 4)
                        .background(Color.white.opacity(0.05))
                        .overlay(Capsule().stroke(Color.white.opacity(0.11), lineWidth: 0.9))
                        .clipShape(Capsule())
                    }
                    .buttonStyle(.plain)
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 8)
                .background(Color(hex: 0x101723).opacity(0.55))
                .overlay(alignment: .bottom) { Rectangle().fill(Color.white.opacity(0.05)).frame(height: 1) }

                ScrollView {
                    LazyVStack(spacing: 0) {
                        ForEach(filtered) { row in
                            resonanceCoinRow(row: row, isSel: activeSym == row.symbol, accent: accent, glow: glow)
                        }
                    }
                }
            }
            .frame(width: 380)
            .background(Color(hex: 0x0B1018).opacity(0.94))
            .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).stroke(Color.white.opacity(0.09), lineWidth: 1))
            .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
        }
    }

    private func resonanceCoinRow(row: GlobalSpikeCoinFlowRow, isSel: Bool, accent: Color, glow: Color) -> some View {
        HStack(spacing: 8) {
            CoinAvatarView(symbol: row.symbol, size: 20)
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 4) {
                    Text(PriceFormatter.shortSymbol(row.symbol))
                        .font(.system(size: 12.5, weight: .bold, design: .monospaced))
                        .foregroundStyle(.white)
                    if row.isLater {
                        Text("新增")
                            .font(.system(size: 9, weight: .bold))
                            .foregroundStyle(glow)
                            .padding(.horizontal, 4.5)
                            .padding(.vertical, 1)
                            .background(accent.opacity(0.22))
                            .clipShape(RoundedRectangle(cornerRadius: 4))
                    }
                }
                Text(PriceFormatter.shanghaiShort(ms: row.observedMs))
                    .font(.system(size: 10, design: .monospaced))
                    .foregroundStyle(Color(hex: 0x8B98AB))
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 2) {
                Text(row.price.map { PriceFormatter.format($0) } ?? "—")
                    .font(.system(size: 12, weight: .semibold, design: .monospaced))
                    .foregroundStyle(Color(hex: 0xEEF3F8))
                if let d = row.depthPct {
                    Text(String(format: "%@ %.2f%%", row.isOutside == true ? "轨外" : "收回", abs(d)))
                        .font(.system(size: 10, weight: .semibold, design: .monospaced))
                        .foregroundStyle(row.isOutside == true ? glow : Color(hex: 0x94A3B8))
                }
            }
            Button {
                jumpToChart(symbol: row.symbol, timeMs: row.observedMs)
            } label: {
                Image(systemName: "arrow.up.right.square")
                    .font(.system(size: 12))
                    .foregroundStyle(Color(hex: 0x8B98AB))
            }
            .buttonStyle(.plain)
            .help("在主终端打开 \(PriceFormatter.shortSymbol(row.symbol)) 5m 图")
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 9)
        .background(isSel ? accent.opacity(0.14) : Color.clear)
        .overlay(alignment: .leading) {
            if isSel {
                RoundedRectangle(cornerRadius: 2)
                    .fill(glow)
                    .frame(width: 3.5)
                    .padding(.vertical, 5)
            }
        }
        .overlay(alignment: .bottom) { Rectangle().fill(Color.white.opacity(0.05)).frame(height: 1) }
        .contentShape(Rectangle())
        .onTapGesture {
            if !row.symbol.hasPrefix("TEST") {
                focusedResonanceSymbol = row.symbol
            }
        }
    }

    private func resonanceFooterDock(alert: GlobalSpikeAlert, accent: Color, glow: Color) -> some View {
        let acking = controller.ackPendingIds.contains(alert.id)
        return HStack(spacing: 12) {
            soundToggleCircleButton(accent: accent, glow: glow)

            Button {
                Task { await controller.acknowledge(id: alert.id) }
            } label: {
                HStack(spacing: 8) {
                    if acking {
                        ProgressView().controlSize(.small)
                    } else {
                        Image(systemName: "checkmark.circle.fill")
                            .font(.system(size: 15, weight: .bold))
                    }
                    Text(acking ? "确认中…" : "知道了（全端确认）")
                        .font(.system(size: 15, weight: .heavy))
                }
                .foregroundStyle(alert.isLower ? Color(hex: 0x031910) : .white)
                .frame(maxWidth: .infinity)
                .frame(height: 48)
                .background(LinearGradient(colors: [accent, glow], startPoint: .leading, endPoint: .trailing))
                .clipShape(Capsule())
                .shadow(color: accent.opacity(0.45), radius: 18, y: 4)
            }
            .disabled(acking)
            .buttonStyle(TactileButtonStyle())

            Button {
                withAnimation(AppMotion.sheet) { controller.minimize() }
            } label: {
                Text("暂藏看图 (Esc)")
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundStyle(Color(hex: 0xCBD5E1))
                    .padding(.horizontal, 16)
                    .frame(height: 48)
                    .background(Color(hex: 0x141C28).opacity(0.94))
                    .overlay(Capsule().stroke(Color.white.opacity(0.14), lineWidth: 1))
                    .clipShape(Capsule())
            }
            .buttonStyle(TactileButtonStyle())
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
        .background(Color(hex: 0x070B12).opacity(0.95))
        .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).stroke(Color.white.opacity(0.09), lineWidth: 1))
        .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
    }

    // MARK: - Shared Dark Command Components & Actions

    private func darkMetricCell(label: String, value: String, valueColor: Color, sub: String) -> some View {
        VStack(spacing: 3) {
            Text(label)
                .font(.system(size: 10.5, weight: .medium))
                .foregroundStyle(Color(hex: 0x8B98AB))
            Text(value)
                .font(.system(size: 16, weight: .bold, design: .monospaced))
                .monospacedDigit()
                .contentTransition(.numericText())
                .foregroundStyle(valueColor)
                .lineLimit(1)
            Text(sub.isEmpty ? "—" : sub)
                .font(.system(size: 10, design: .monospaced))
                .foregroundStyle(Color(hex: 0x64748B))
                .lineLimit(1)
        }
        .frame(maxWidth: .infinity)
        .padding(.horizontal, 8)
    }

    private func darkMetricDivider() -> some View {
        Rectangle().fill(Color.white.opacity(0.08)).frame(width: 1, height: 34)
    }

    private func darkFilterPill(_ kind: GlobalSpikeCoinFilter, count: Int, accent: Color, glow: Color) -> some View {
        let sel = (coinFilter == kind)
        return Button {
            withAnimation(AppMotion.snappy) { coinFilter = kind }
        } label: {
            HStack(spacing: 3) {
                Text(kind.rawValue)
                Text("\(count)")
                    .font(.system(size: 9.5, weight: .bold, design: .monospaced))
                    .foregroundStyle(sel ? glow : Color(hex: 0x64748B))
            }
            .font(.system(size: 10.5, weight: sel ? .semibold : .medium))
            .foregroundStyle(sel ? .white : Color(hex: 0xB7C3D3))
            .padding(.horizontal, 9)
            .padding(.vertical, 4)
            .background(sel ? accent.opacity(0.22) : Color.white.opacity(0.04))
            .overlay(Capsule().stroke(sel ? glow.opacity(0.55) : Color.white.opacity(0.09), lineWidth: 0.9))
            .clipShape(Capsule())
        }
        .buttonStyle(.plain)
    }

    private func soundToggleCircleButton(accent: Color, glow: Color) -> some View {
        Button {
            controller.toggleSound()
        } label: {
            Image(systemName: controller.soundEnabled ? "speaker.wave.2.fill" : "speaker.slash.fill")
                .font(.system(size: 16, weight: .semibold))
                .foregroundStyle(controller.soundEnabled ? glow : Color(hex: 0x8B98AB))
                .frame(width: 48, height: 48)
                .background(controller.soundEnabled ? accent.opacity(0.18) : Color(hex: 0x141C28).opacity(0.92))
                .overlay(Circle().stroke(controller.soundEnabled ? glow.opacity(0.6) : Color.white.opacity(0.14), lineWidth: 1))
                .clipShape(Circle())
        }
        .buttonStyle(TactileButtonStyle())
        .help(controller.soundEnabled ? "循环警报声已开（点击静音）" : "已静音（点击开启循环警报声）")
    }

    private func jumpToChart(symbol: String, timeMs: Double) {
        if !symbol.hasPrefix("TEST") {
            store.activeTab.setSymbol(symbol, period: .m5, focusTime: timeMs / 1000.0)
        }
        controller.minimize()
        GlobalAlarmFullscreenPresenter.shared.focusMainAppWindow()
    }

    private func jumpLiveToMainTerminal(alert: LivePaperOpenAlert, period: CandlePeriod, acknowledge: Bool) {
        if let firstTrack = alert.tracks.first {
            store.selectedPaperTrack = firstTrack.trackName
            store.selectedPaperPositionId = firstTrack.positionId
        }
        store.activeTab.overlayConfig.showPaperTrades = true
        store.activeTab.setSymbol(alert.symbol, period: period, focusTime: alert.fillMs / 1000.0)
        if acknowledge {
            controller.acknowledgeLiveOpen(id: alert.id)
        } else {
            controller.minimize()
        }
        GlobalAlarmFullscreenPresenter.shared.focusMainAppWindow()
    }

    private func openLiveTrackInMainTerminal(trackName: String, alert: LivePaperOpenAlert, period: CandlePeriod) {
        store.selectedPaperTrack = trackName
        if let leg = alert.tracks.first(where: { $0.trackName == trackName }) {
            store.selectedPaperPositionId = leg.positionId
        }
        store.activeDockTab = .paper
        store.rightSidebarVisible = true
        store.activeTab.overlayConfig.showPaperTrades = true
        store.activeTab.setSymbol(alert.symbol, period: period, focusTime: alert.fillMs / 1000.0)
        controller.acknowledgeLiveOpen(id: alert.id)
        GlobalAlarmFullscreenPresenter.shared.focusMainAppWindow()
    }
}

private extension View {
    func staggeredEntrance(visible: Bool) -> some View {
        self
            .opacity(visible ? 1.0 : 0.0)
            .offset(y: visible ? 0 : 24)
            .scaleEffect(visible ? 1.0 : 0.985)
    }
}

// MARK: - Minimized Floating Restore Pill (Shown When User Presses Esc / "暂藏看图")

struct GlobalSpikeMinimizedBanner: View {
    var store: WorkspaceStore
    let palette: TerminalPalette

    private var controller: GlobalSpikeAlarmController { store.globalSpikeAlarm }

    var body: some View {
        if let sel = controller.effectiveSelection {
            switch sel {
            case .liveOpen(let id):
                if let live = controller.liveOpenAlerts.first(where: { $0.id == id }) {
                    let tint = live.isLong ? palette.bull : palette.bear
                    pillBody(
                        tint: tint,
                        title: "LIVE 开仓 · \(live.shortSymbol) \(live.isLong ? "多" : "空") (\(live.trackCount)轨)",
                        isTest: live.isTest,
                        onAck: { controller.acknowledgeLiveOpen(id: live.id) }
                    )
                }
            case .resonance(let id):
                if let alert = controller.activeAlerts.first(where: { $0.id == id }) {
                    let tint = alert.isLower ? palette.bull : palette.bear
                    pillBody(
                        tint: tint,
                        title: alert.isLower ? "全市场下轨共振 \(alert.n) 币" : "全市场上轨共振 \(alert.n) 币",
                        isTest: alert.isTest,
                        onAck: { Task { await controller.acknowledge(id: alert.id) } }
                    )
                }
            }
        }
    }

    private func pillBody(tint: Color, title: String, isTest: Bool, onAck: @escaping () -> Void) -> some View {
        HStack(spacing: 9) {
            Circle()
                .fill(tint)
                .frame(width: 7, height: 7)

            Button {
                withAnimation(AppMotion.sheet) { controller.restore() }
            } label: {
                HStack(spacing: 6) {
                    Text(title)
                        .font(AppFont.caption(.semibold))
                        .foregroundStyle(palette.textPrimary)
                    if isTest {
                        Text("测试")
                            .font(.system(size: 9, weight: .bold))
                            .foregroundStyle(palette.warn)
                    }
                    Text("点击全屏展开")
                        .font(AppFont.micro(.medium))
                        .foregroundStyle(tint)
                }
            }
            .buttonStyle(.plain)

            Button {
                controller.toggleSound()
            } label: {
                Image(systemName: controller.soundEnabled ? "speaker.wave.2.fill" : "speaker.slash")
                    .font(.system(size: 11))
                    .foregroundStyle(palette.textSecondary)
            }
            .buttonStyle(.plain)
            .help(controller.soundEnabled ? "静音" : "开启提示音")

            Button {
                onAck()
            } label: {
                Text("知道了")
                    .font(.system(size: 10.5, weight: .semibold))
                    .foregroundStyle(.white)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3)
                    .background(tint)
                    .clipShape(Capsule())
            }
            .buttonStyle(TactileButtonStyle())
        }
        .padding(.horizontal, 13)
        .padding(.vertical, 6.5)
        .background {
            ZStack {
                VisualEffectBlur(
                    material: palette.darkChrome ? .hudWindow : .popover,
                    blendingMode: .withinWindow,
                    isEmphasized: true
                )
                palette.chromeBg.opacity(0.86)
            }
        }
        .clipShape(Capsule())
        .overlay(Capsule().stroke(tint.opacity(0.55), lineWidth: 1.1))
        .proPopoverShadow(dark: palette.darkChrome, elevated: false)
    }
}

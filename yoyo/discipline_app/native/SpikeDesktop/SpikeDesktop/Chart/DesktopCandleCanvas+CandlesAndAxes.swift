import AppKit
import SwiftUI

struct RayPriceTag {
    let price: Double
    let y: CGFloat
    let color: Color

    func rect(in axis: CGRect, occupiedBands: [ClosedRange<CGFloat>], placed: [CGRect]) -> CGRect? {
        let height: CGFloat = 20
        let top = min(max(y - height / 2, axis.minY), axis.maxY - height)
        var rect = CGRect(x: axis.minX, y: top, width: axis.width - 5, height: height)
        // Keep the tag on its price row when another badge or the unit header owns the axis.
        if top < axis.minY + 27 || occupiedBands.contains(where: { ($0.lowerBound - 4 ... $0.upperBound + 4).contains(rect.midY) }) {
            rect.origin.x = axis.minX - ChartAxisPlusButton.width - 5 - rect.width
        }
        while placed.contains(where: { $0.intersects(rect.insetBy(dx: -1, dy: -1)) }) {
            rect.origin.x = min(rect.minX, axis.minX - ChartAxisPlusButton.width - 3) - rect.width - 2
        }
        return rect.minX >= 0 ? rect : nil
    }
}

struct LivePriceBadgeLayout {
    let badgeRect: CGRect
    let axisTextX: CGFloat
    let badgeTextColor: Color
    let barCloseEpoch: Double
    let showCountdown: Bool
}

struct LiveCandleCountdownOverlay: View {
    let layout: LivePriceBadgeLayout
    @State private var isAppActive: Bool = NSApp?.isActive ?? true

    var body: some View {
        Group {
            if isAppActive {
                TimelineView(.periodic(from: .now, by: 1.0)) { timeline in
                    countdownText(at: timeline.date)
                }
            } else {
                countdownText(at: Date())
            }
        }
        .allowsHitTesting(false)
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            isAppActive = true
        }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didResignActiveNotification)) { _ in
            isAppActive = false
        }
    }

    private func countdownText(at now: Date) -> some View {
        let remaining = max(0, Int(layout.barCloseEpoch - now.timeIntervalSince1970))
        let h = remaining / 3600
        let m = (remaining % 3600) / 60
        let s = remaining % 60
        let text = h > 0 ? String(format: "%02d:%02d:%02d", h, m, s) : String(format: "%02d:%02d", m, s)
        return Text(text)
            .font(.system(size: 11.0, weight: .regular))
            .monospacedDigit()
            .foregroundStyle(layout.badgeTextColor.opacity(0.92))
            .frame(width: max(40, layout.badgeRect.maxX - layout.axisTextX), height: 14, alignment: .leading)
            .offset(x: layout.axisTextX, y: layout.badgeRect.minY + 24.0 - 7.0)
    }
}

extension DesktopCandleCanvas {
    func livePriceBadgeLayout(mapper: ChartCoordinateMapper, metrics: ChartLayoutMetrics, now: Date) -> LivePriceBadgeLayout? {
        guard replayPayload == nil, controller.historyWindow == nil, let last = activeBars.last else { return nil }
        let rawLastY = mapper.y(forPrice: last.close)
        guard rawLastY >= 28 && rawLastY <= metrics.plotRect.maxY - 12 else { return nil }

        let axisTextX = metrics.priceAxisRect.minX + 8
        let axisTagWidth = ChartLayoutMetrics.rightAxisWidth - 5
        let badgeTextColor = priceBadge(at: activeBars.count - 1).text

        let barCloseEpoch = last.time + activePeriod.seconds
        let remaining = max(0, Int(barCloseEpoch - now.timeIntervalSince1970))
        let showCountdown = !isBarReplayActive && remaining <= Int(activePeriod.seconds)
        let badgeH: CGFloat = showCountdown ? 34 : 21
        let badgeRect = CGRect(
            x: metrics.priceAxisRect.minX,
            y: min(max(rawLastY - badgeH * 0.5, 28), metrics.plotRect.maxY - badgeH - 2),
            width: axisTagWidth,
            height: badgeH
        )
        return LivePriceBadgeLayout(
            badgeRect: badgeRect,
            axisTextX: axisTextX,
            badgeTextColor: badgeTextColor,
            barCloseEpoch: barCloseEpoch,
            showCountdown: showCountdown
        )
    }

    // MARK: - Physical-Pixel Retina TradingView Candles (1:1 Lightweight Charts Geometry & Symmetry)

    func drawCandles(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper, range: ClosedRange<Int>? = nil) {
        let curBars = activeBars
        guard let vis = range ?? mapper.visibleIndexRange() else { return }

        let scale = max(1.0, effectiveDisplayScale)
        let px = 1.0 / scale
        let geom = CandleGeometryCalculator.dimensions(spacing: mapper.spacing, backingScale: scale)
        let bodyW = geom.bodyPx * px
        let wickW = geom.wickPx * px
        let halfPadPx = (geom.bodyPx - geom.wickPx) * 0.5 // Exact integer because parity matches!
        let hollowBull = config.wrappedValue.hollowBullCandles
        let appearance = candleAppearance
        let highlightsMonday = highlightsMondayCandles
        let keyWindows = candleKeyWindows
        let pSec = activePeriod.seconds

        func isKeyCandle(_ barTime: Double) -> Bool {
            guard !keyWindows.isEmpty else { return false }
            let barEnd = barTime + pSec
            for kw in keyWindows {
                if barTime < kw.end && kw.end <= barEnd + 1.0 { return true }
                if barTime >= kw.start && barEnd <= kw.end + 1.0 { return true }
            }
            return false
        }

        @inline(__always)
        func candleRects(_ b: Candle) -> (wickX: CGFloat, yH: CGFloat, yL: CGFloat, bodyRect: CGRect) {
            let wickLeftPx = round(mapper.x(atTime: b.time) * scale - geom.wickPx * 0.5)
            let wickX = wickLeftPx * px
            let bodyX = (wickLeftPx - halfPadPx) * px
            let yH = floor(mapper.y(forPrice: b.high) * scale) * px
            let yL = max(yH + px, ceil(mapper.y(forPrice: b.low) * scale) * px)
            let yO = mapper.y(forPrice: b.open)
            let yC = mapper.y(forPrice: b.close)
            let top = round(min(yO, yC) * scale) * px
            let rawBottom = round(max(yO, yC) * scale) * px
            let bottom = max(top + px, rawBottom)
            return (wickX, yH, yL, CGRect(x: bodyX, y: top, width: bodyW, height: bottom - top))
        }

        if appearance != .custom {
            if appearance == .ocean {
                // Playbook Ocean Slate: 1:1 calm ice-blue up / deep-slate down + muted emerald NY Monday candles
                var monUpWick = Path(), monUpBody = Path(), monUpBorder = Path()
                var monDnWick = Path(), monDnBody = Path(), monDnBorder = Path()
                var ordUpWick = Path(), ordUpBody = Path(), ordUpBorder = Path()
                var ordDnWick = Path(), ordDnBody = Path(), ordDnBorder = Path()
                var keyFill = Path()
                let bInset = wickW * 0.5

                for i in vis {
                    let b = curBars[i]
                    let g = candleRects(b)
                    let bodyRect = g.bodyRect
                    let top = bodyRect.minY, bottom = bodyRect.maxY
                    let hasBorder = geom.bodyPx >= 3 && bodyRect.height >= px * 2

                    if isKeyCandle(b.time) {
                        keyFill.addRect(CGRect(x: g.wickX, y: g.yH, width: wickW, height: max(px, g.yL - g.yH)))
                        keyFill.addRect(bodyRect)
                        continue
                    }

                    let isMon = highlightsMonday && SpikeCloudV19Engine.isNyMonday(epochSeconds: b.time, periodSeconds: pSec)
                    let up = b.isBullish

                    if isMon {
                        if up {
                            if top > g.yH { monUpWick.addRect(CGRect(x: g.wickX, y: g.yH, width: wickW, height: top - g.yH)) }
                            if g.yL > bottom { monUpWick.addRect(CGRect(x: g.wickX, y: bottom, width: wickW, height: g.yL - bottom)) }
                            if !(hollowBull && geom.bodyPx >= 5 && bodyRect.height >= 2) { monUpBody.addRect(bodyRect) }
                            if hasBorder { monUpBorder.addRect(bodyRect.insetBy(dx: bInset, dy: bInset)) }
                        } else {
                            if top > g.yH { monDnWick.addRect(CGRect(x: g.wickX, y: g.yH, width: wickW, height: top - g.yH)) }
                            if g.yL > bottom { monDnWick.addRect(CGRect(x: g.wickX, y: bottom, width: wickW, height: g.yL - bottom)) }
                            monDnBody.addRect(bodyRect)
                            if hasBorder { monDnBorder.addRect(bodyRect.insetBy(dx: bInset, dy: bInset)) }
                        }
                    } else {
                        if up {
                            if top > g.yH { ordUpWick.addRect(CGRect(x: g.wickX, y: g.yH, width: wickW, height: top - g.yH)) }
                            if g.yL > bottom { ordUpWick.addRect(CGRect(x: g.wickX, y: bottom, width: wickW, height: g.yL - bottom)) }
                            if !(hollowBull && geom.bodyPx >= 5 && bodyRect.height >= 2) { ordUpBody.addRect(bodyRect) }
                            if hasBorder { ordUpBorder.addRect(bodyRect.insetBy(dx: bInset, dy: bInset)) }
                        } else {
                            if top > g.yH { ordDnWick.addRect(CGRect(x: g.wickX, y: g.yH, width: wickW, height: top - g.yH)) }
                            if g.yL > bottom { ordDnWick.addRect(CGRect(x: g.wickX, y: bottom, width: wickW, height: g.yL - bottom)) }
                            ordDnBody.addRect(bodyRect)
                            if hasBorder { ordDnBorder.addRect(bodyRect.insetBy(dx: bInset, dy: bInset)) }
                        }
                    }
                }

                ctx.drawLayer { layer in
                    layer.clip(to: Path(mapper.plot))
                    // Ordinary down (deep slate body + soft slate-blue wick/border)
                    if !ordDnWick.isEmpty { layer.fill(ordDnWick, with: .color(OceanCandle.down.edge)) }
                    if !ordDnBody.isEmpty { layer.fill(ordDnBody, with: .color(OceanCandle.down.body)) }
                    if !ordDnBorder.isEmpty { layer.stroke(ordDnBorder, with: .color(OceanCandle.down.edge), lineWidth: wickW) }
                    // Ordinary up (calm ice-blue body + bright ice-blue wick/border)
                    if !ordUpWick.isEmpty { layer.fill(ordUpWick, with: .color(OceanCandle.up.edge)) }
                    if !ordUpBody.isEmpty { layer.fill(ordUpBody, with: .color(OceanCandle.up.body)) }
                    if !ordUpBorder.isEmpty { layer.stroke(ordUpBorder, with: .color(OceanCandle.up.edge), lineWidth: wickW) }
                    // NY Monday down (muted deep emerald)
                    if !monDnWick.isEmpty { layer.fill(monDnWick, with: .color(OceanCandle.mondayDown.edge)) }
                    if !monDnBody.isEmpty { layer.fill(monDnBody, with: .color(OceanCandle.mondayDown.body)) }
                    if !monDnBorder.isEmpty { layer.stroke(monDnBorder, with: .color(OceanCandle.mondayDown.edge), lineWidth: wickW) }
                    // NY Monday up (soft emerald)
                    if !monUpWick.isEmpty { layer.fill(monUpWick, with: .color(OceanCandle.mondayUp.edge)) }
                    if !monUpBody.isEmpty { layer.fill(monUpBody, with: .color(OceanCandle.mondayUp.body)) }
                    if !monUpBorder.isEmpty { layer.stroke(monUpBorder, with: .color(OceanCandle.mondayUp.edge), lineWidth: wickW) }
                    if !keyFill.isEmpty { layer.fill(keyFill, with: .color(appearance.keyColor(in: palette))) }
                    if hasAnyIndicatorCandleOverride {
                        for i in vis {
                            guard let overrideCol = indicatorCandleColorOverride(at: i) else { continue }
                            let g = candleRects(curBars[i])
                            layer.fill(Path(CGRect(x: g.wickX, y: g.yH, width: wickW, height: max(px, g.yL - g.yH))), with: .color(overrideCol))
                            layer.fill(Path(g.bodyRect), with: .color(overrideCol))
                        }
                    }
                }
                return
            }

            var ordFill = Path()
            var ordHollow = Path()
            var monFill = Path()
            var monHollow = Path()
            var keyFill = Path()

            for i in vis {
                let b = curBars[i]
                let g = candleRects(b)
                let bodyRect = g.bodyRect
                let top = bodyRect.minY, bottom = bodyRect.maxY, h = bodyRect.height

                if isKeyCandle(b.time) {
                    keyFill.addRect(CGRect(x: g.wickX, y: g.yH, width: wickW, height: max(px, g.yL - g.yH)))
                    keyFill.addRect(bodyRect)
                } else if highlightsMonday && SpikeCloudV19Engine.isNyMonday(epochSeconds: b.time, periodSeconds: pSec) {
                    if b.isBullish && geom.bodyPx >= 5 && h >= 2 && hollowBull {
                        if top > g.yH { monFill.addRect(CGRect(x: g.wickX, y: g.yH, width: wickW, height: top - g.yH)) }
                        if g.yL > bottom { monFill.addRect(CGRect(x: g.wickX, y: bottom, width: wickW, height: g.yL - bottom)) }
                        monHollow.addRect(bodyRect.insetBy(dx: px * 0.5, dy: px * 0.5))
                    } else {
                        monFill.addRect(CGRect(x: g.wickX, y: g.yH, width: wickW, height: max(px, g.yL - g.yH)))
                        monFill.addRect(bodyRect)
                    }
                } else {
                    if b.isBullish && geom.bodyPx >= 5 && h >= 2 && hollowBull {
                        if top > g.yH { ordFill.addRect(CGRect(x: g.wickX, y: g.yH, width: wickW, height: top - g.yH)) }
                        if g.yL > bottom { ordFill.addRect(CGRect(x: g.wickX, y: bottom, width: wickW, height: g.yL - bottom)) }
                        ordHollow.addRect(bodyRect.insetBy(dx: px * 0.5, dy: px * 0.5))
                    } else {
                        ordFill.addRect(CGRect(x: g.wickX, y: g.yH, width: wickW, height: max(px, g.yL - g.yH)))
                        ordFill.addRect(bodyRect)
                    }
                }
            }

            let ordCol = Color(hex: indicatorSettings.cloudV19.ordinaryCandleHex)
            let monCol = Color(hex: indicatorSettings.cloudV19.mondayCandleHex)
            ctx.drawLayer { layer in
                layer.clip(to: Path(mapper.plot))
                layer.fill(ordFill, with: .color(ordCol))
                if !ordHollow.isEmpty { layer.stroke(ordHollow, with: .color(ordCol), lineWidth: wickW) }
                layer.fill(monFill, with: .color(monCol))
                if !monHollow.isEmpty { layer.stroke(monHollow, with: .color(monCol), lineWidth: wickW) }
                if !keyFill.isEmpty { layer.fill(keyFill, with: .color(appearance.keyColor(in: palette))) }
                if hasAnyIndicatorCandleOverride {
                    for i in vis {
                        guard let overrideCol = indicatorCandleColorOverride(at: i) else { continue }
                        let g = candleRects(curBars[i])
                        layer.fill(Path(CGRect(x: g.wickX, y: g.yH, width: wickW, height: max(px, g.yL - g.yH))), with: .color(overrideCol))
                        layer.fill(Path(g.bodyRect), with: .color(overrideCol))
                    }
                }
            }
            return
        }

        // 1:1 TradingView customizable Body / Border / Wick rendering (with Prev-Close color option & 1.0pt crisp wicks)
        let tintMonday = tintsCustomMondayCandles
        func drawCustom(_ cs: CandleStyleSettings, monday: Bool, in ctx: inout GraphicsContext) {
            let borderW = wickW
            let borderInset = borderW * 0.5
            let splitBullWick = hollowBull || !cs.showBody || cs.bodyUp.opacity < 0.99 || cs.wickUp != cs.bodyUp
            let splitBearWick = !cs.showBody || cs.bodyDown.opacity < 0.99 || cs.wickDown != cs.bodyDown

            var bullWickPath = Path()
            var bearWickPath = Path()
            var bullBodyPath = Path()
            var bearBodyPath = Path()
            var bullBorderPath = Path()
            var bearBorderPath = Path()

            for i in vis {
                let b = curBars[i]
                if tintMonday && SpikeCloudV19Engine.isNyMonday(epochSeconds: b.time, periodSeconds: pSec) != monday { continue }
                let isUp: Bool = {
                    if cs.colorBasedOnPrevClose && i > 0 {
                        return b.close >= curBars[i - 1].close
                    }
                    return b.isBullish
                }()
                let g = candleRects(b)
                let bodyRect = g.bodyRect
                let top = bodyRect.minY, bottom = bodyRect.maxY, h = bodyRect.height
                let canStrokeBorder = geom.bodyPx >= (geom.wickPx * 2 + 1) && h >= max(2.0, borderW)

                if isUp {
                    let isHollowNow = hollowBull && canStrokeBorder
                    if cs.showWick {
                        if splitBullWick || isHollowNow {
                            if top > g.yH { bullWickPath.addRect(CGRect(x: g.wickX, y: g.yH, width: wickW, height: top - g.yH)) }
                            if g.yL > bottom { bullWickPath.addRect(CGRect(x: g.wickX, y: bottom, width: wickW, height: g.yL - bottom)) }
                        } else {
                            bullWickPath.addRect(CGRect(x: g.wickX, y: g.yH, width: wickW, height: max(px, g.yL - g.yH)))
                        }
                    }
                    if isHollowNow {
                        bullBorderPath.addRect(bodyRect.insetBy(dx: borderInset, dy: borderInset))
                    } else {
                        if cs.showBody && cs.bodyUp.opacity > 0.001 {
                            bullBodyPath.addRect(bodyRect)
                        }
                        if cs.showBorder && cs.borderUp.opacity > 0.001 {
                            if canStrokeBorder {
                                bullBorderPath.addRect(bodyRect.insetBy(dx: borderInset, dy: borderInset))
                            } else if !cs.showBody || cs.bodyUp.opacity <= 0.001 {
                                bullBorderPath.addRect(bodyRect)
                            }
                        }
                    }
                } else {
                    if cs.showWick {
                        if splitBearWick {
                            if top > g.yH { bearWickPath.addRect(CGRect(x: g.wickX, y: g.yH, width: wickW, height: top - g.yH)) }
                            if g.yL > bottom { bearWickPath.addRect(CGRect(x: g.wickX, y: bottom, width: wickW, height: g.yL - bottom)) }
                        } else {
                            bearWickPath.addRect(CGRect(x: g.wickX, y: g.yH, width: wickW, height: max(px, g.yL - g.yH)))
                        }
                    }
                    if cs.showBody && cs.bodyDown.opacity > 0.001 {
                        bearBodyPath.addRect(bodyRect)
                    }
                    if cs.showBorder && cs.borderDown.opacity > 0.001 {
                        if canStrokeBorder {
                            bearBorderPath.addRect(bodyRect.insetBy(dx: borderInset, dy: borderInset))
                        } else if !cs.showBody || cs.bodyDown.opacity <= 0.001 {
                            bearBorderPath.addRect(bodyRect)
                        }
                    }
                }
            }

            ctx.drawLayer { layer in
                layer.clip(to: Path(mapper.plot))
                if !bullWickPath.isEmpty { layer.fill(bullWickPath, with: .color(cs.wickUp.swiftUIColor)) }
                if !bearWickPath.isEmpty { layer.fill(bearWickPath, with: .color(cs.wickDown.swiftUIColor)) }
                if !bullBodyPath.isEmpty { layer.fill(bullBodyPath, with: .color(cs.bodyUp.swiftUIColor)) }
                if !bearBodyPath.isEmpty { layer.fill(bearBodyPath, with: .color(cs.bodyDown.swiftUIColor)) }
                if !bullBorderPath.isEmpty {
                    let bCol = cs.showBorder ? cs.borderUp.swiftUIColor : cs.bodyUp.opaqueColor
                    layer.stroke(bullBorderPath, with: .color(bCol), lineWidth: borderW)
                }
                if !bearBorderPath.isEmpty {
                    layer.stroke(bearBorderPath, with: .color(cs.borderDown.swiftUIColor), lineWidth: borderW)
                }
                if (!tintMonday || monday) && hasAnyIndicatorCandleOverride {
                    for i in vis {
                        guard let overrideCol = indicatorCandleColorOverride(at: i) else { continue }
                        let g = candleRects(curBars[i])
                        layer.fill(Path(CGRect(x: g.wickX, y: g.yH, width: wickW, height: max(px, g.yL - g.yH))), with: .color(overrideCol))
                        layer.fill(Path(g.bodyRect), with: .color(overrideCol))
                    }
                }
            }
        }
        drawCustom(candleStyle, monday: false, in: &ctx)
        if tintMonday {
            let tinted = V6MondayDisplayPreference.tinted(candleStyle, color: indicatorSettings.cloudV19.mondayCandleHex)
            drawCustom(tinted, monday: true, in: &ctx)
        }
    }


    // MARK: - Backtest Replay & Event Markers

    func drawBacktestReplay(ctx: inout GraphicsContext, replay: StrategyBacktestCandlesPayload, mapper: ChartCoordinateMapper) {
        let trade = replay.backtestTrade
        let fills = trade.fills
        let plot = mapper.plot
        let entryT = (fills?.entryStartMs ?? trade.entryStartMs ?? trade.entryMs) / 1000.0
        let exitT = (fills?.exitStartMs ?? trade.exitMs) / 1000.0
        let currentEndSec = (activeBars.last?.time ?? Double.infinity) + activePeriod.seconds
        let entryReached = entryT <= currentEndSec
        let exitReached = !trade.isOpenPaper && (exitT <= currentEndSec)

        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))

            guard entryReached else { return }

            if let ep = fills?.entryPrice, ep > 0 {
                let ex = mapper.x(atTime: entryT)
                let ey = mapper.y(forPrice: ep)
                let rightX = exitReached
                    ? max(ex + 20, mapper.x(atTime: exitT))
                    : max(ex + 20, mapper.x(atTime: activeBars.last?.time ?? entryT))

                if exitReached, let xp = fills?.exitPrice, xp > 0 {
                    let xy = mapper.y(forPrice: xp)
                    let isProfit = (trade.pnl ?? 0) >= 0
                    let fillCol = (isProfit ? palette.bull : palette.bear).opacity(0.11)
                    let box = CGRect(x: ex, y: min(ey, xy), width: max(4, rightX - ex), height: max(2, abs(xy - ey)))
                    layer.fill(Path(box), with: .color(fillCol))
                }

                // Draw strategy stop-loss & take-profit levels when provided (live-tl4h or forward paper)
                if let sl = replay.trendline?.stopPrice ?? fills?.stopPrice, sl > 0 {
                    let sy = snapHalf(mapper.y(forPrice: sl))
                    if sy >= plot.minY - 8 && sy <= plot.maxY + 8 {
                        var slPath = Path()
                        slPath.move(to: CGPoint(x: ex, y: sy))
                        slPath.addLine(to: CGPoint(x: rightX, y: sy))
                        layer.stroke(slPath, with: .color(palette.bear.opacity(0.82)), style: StrokeStyle(lineWidth: 1.15, dash: [4, 3]))
                        layer.draw(
                            Text("止损 \(PriceFormatter.format(sl))").font(.system(size: 9.5, weight: .semibold)).monospacedDigit().foregroundStyle(palette.bear),
                            at: CGPoint(x: min(plot.maxX - 8, rightX - 4), y: sy - 7),
                            anchor: .trailing
                        )
                    }
                }
                if let tp = replay.trendline?.targetPrice ?? fills?.targetPrice, tp > 0 {
                    let ty = snapHalf(mapper.y(forPrice: tp))
                    if ty >= plot.minY - 8 && ty <= plot.maxY + 8 {
                        var tpPath = Path()
                        tpPath.move(to: CGPoint(x: ex, y: ty))
                        tpPath.addLine(to: CGPoint(x: rightX, y: ty))
                        layer.stroke(tpPath, with: .color(palette.bull.opacity(0.82)), style: StrokeStyle(lineWidth: 1.15, dash: [4, 3]))
                        layer.draw(
                            Text("目标 \(PriceFormatter.format(tp))").font(.system(size: 9.5, weight: .semibold)).monospacedDigit().foregroundStyle(palette.bull),
                            at: CGPoint(x: min(plot.maxX - 8, rightX - 4), y: ty - 7),
                            anchor: .trailing
                        )
                    }
                }

                var entryLine = Path()
                entryLine.move(to: CGPoint(x: ex, y: snapHalf(ey)))
                entryLine.addLine(to: CGPoint(x: rightX, y: snapHalf(ey)))
                layer.stroke(entryLine, with: .color(palette.accent), lineWidth: 1.5)

                drawReplayBadge(layer: &layer, x: ex, y: ey, text: "\(trade.side >= 0 ? "① 开多" : "① 开空") \(PriceFormatter.format(ep))", color: palette.accent, above: trade.side < 0)
            }

            if exitReached {
                if let legs = fills?.exitLegs, !legs.isEmpty {
                    for (i, leg) in legs.enumerated() {
                        guard let p = leg.price, let tMs = leg.startMs ?? leg.timeMs else { continue }
                        if tMs / 1000.0 > currentEndSec { continue }
                        let lx = mapper.x(atTime: tMs / 1000.0)
                        let ly = mapper.y(forPrice: p)
                        let tag = leg.label ?? (legs.count == 1 ? "② 平仓" : "② 出场\(i + 1)")
                        drawReplayBadge(layer: &layer, x: lx, y: ly, text: "\(tag) \(PriceFormatter.format(p))", color: palette.canvasTextPrimary, above: trade.side >= 0)
                    }
                } else if let xp = fills?.exitPrice, xp > 0 {
                    let xx = mapper.x(atTime: exitT)
                    let xy = mapper.y(forPrice: xp)
                    drawReplayBadge(layer: &layer, x: xx, y: xy, text: "② 平仓 \(PriceFormatter.format(xp))", color: (trade.pnl ?? 0) >= 0 ? palette.bull : palette.bear, above: trade.side >= 0)
                }
            }

            if let score = trade.entryRules?.score, let scoreClose = fills?.scoreCloseMs, scoreClose / 1000.0 <= currentEndSec {
                let st = scoreClose / 1000.0
                if let idx = mapper.nearestCandleIndex(atTime: st) {
                    let sx = mapper.x(atTime: activeBars[idx].time)
                    let sy = mapper.y(forPrice: activeBars[idx].low) + 14
                    drawReplayBadge(layer: &layer, x: sx, y: sy, text: String(format: "评分 %.3f", score), color: palette.warn, above: false)
                }
            }
        }
    }

    func drawReplayBadge(layer: inout GraphicsContext, x: CGFloat, y: CGFloat, text: String, color: Color, above: Bool) {
        let dot = CGRect(x: x - 4, y: y - 4, width: 8, height: 8)
        layer.fill(Path(ellipseIn: dot), with: .color(color))
        layer.stroke(Path(ellipseIn: dot), with: .color(palette.canvasBg), lineWidth: 1.5)
        let w = CGFloat(text.count) * 7.2 + 14
        let by = above ? y - 24 : y + 8
        let rect = CGRect(x: x - w * 0.5, y: by, width: w, height: 18)
        layer.fill(Path(roundedRect: rect, cornerRadius: 3), with: .color(color))
        layer.draw(
            Text(text).font(.system(size: 10, weight: .semibold, design: .monospaced)).foregroundStyle(.white),
            at: CGPoint(x: rect.midX, y: rect.midY)
        )
    }

    /// Clean crisp signal dot only — never obscures candles with bulky text pills.
    func drawMarkers(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper) {
        let plot = mapper.plot
        ctx.drawLayer { layer in
            layer.clip(to: Path(plot))
            for m in eventMarkers {
                if let cutoff = replayCutoffTime, m.time > cutoff { continue }
                let x = mapper.x(atTime: m.time)
                let y = mapper.y(forPrice: m.price)
                guard x >= plot.minX - 40 && x <= plot.maxX + 40 else { continue }
                let col = m.bullish ? palette.bull : palette.bear
                let radius: CGFloat = m.highlight ? 5.0 : 3.6
                let dot = CGRect(x: x - radius, y: y - radius, width: radius * 2, height: radius * 2)
                layer.fill(Path(ellipseIn: dot), with: .color(col))
                layer.stroke(Path(ellipseIn: dot), with: .color(palette.canvasBg), lineWidth: 1.6)
            }
        }
    }

    // MARK: - Axes & Crosshair

    /// 1:1 TradingView right-axis price tag shape: crisp 0px square edge flush on the left divider, subtle 2px rounded right corners.
    func tvAxisTagPath(in rect: CGRect) -> Path {
        UnevenRoundedRectangle(
            topLeadingRadius: 0,
            bottomLeadingRadius: 0,
            bottomTrailingRadius: 2,
            topTrailingRadius: 2,
            style: .continuous
        ).path(in: rect)
    }

    func axisPriceFontSize(for text: String) -> CGFloat {
        text.count >= 9 ? 10.0 : 11.5
    }

    func drawRayPriceTags(ctx: inout GraphicsContext, tags: [RayPriceTag], axis: CGRect, occupiedBands: [ClosedRange<CGFloat>]) {
        var placed: [CGRect] = []
        var prices = Set<Double>()
        for tag in tags.reversed() where prices.insert(tag.price).inserted {
            guard let rect = tag.rect(in: axis, occupiedBands: occupiedBands, placed: placed) else { continue }
            placed.append(rect)
            let text = PriceFormatter.format(tag.price)
            let rgb = tag.color.resolve(in: ctx.environment)
            let luminance = 0.2126 * rgb.linearRed + 0.7152 * rgb.linearGreen + 0.0722 * rgb.linearBlue
            ctx.fill(tvAxisTagPath(in: rect), with: .color(tag.color))
            ctx.draw(
                Text(text).font(chartPrimaryAnnotationFont(weight: .medium))
                    .monospacedDigit().foregroundStyle(luminance > 0.179 ? Color.black : Color.white),
                at: CGPoint(x: rect.minX + 8, y: rect.midY), anchor: .leading
            )
        }
    }

    func drawAxes(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper, metrics: ChartLayoutMetrics, now: Date,
                  drawCountdownInCanvas: Bool, rayTags: [RayPriceTag]) -> [ClosedRange<CGFloat>] {
        // Fill axis backgrounds cleanly (translucent tint when glass mode is active so wallpaper vibrancy flows seamlessly)
        let axisFill = glassMode.isTranslucent ? palette.canvasBg.opacity(palette.darkCanvas ? 0.25 : 0.35) : palette.canvasBg
        ctx.fill(Path(metrics.priceAxisRect), with: .color(axisFill))
        for pane in metrics.subPanes {
            ctx.fill(Path(pane.axisRect), with: .color(axisFill))
        }
        ctx.fill(Path(metrics.timeAxisRect), with: .color(axisFill))
        let cornerRect = CGRect(
            x: metrics.priceAxisRect.minX,
            y: metrics.timeAxisRect.minY,
            width: metrics.priceAxisRect.width,
            height: metrics.timeAxisRect.height
        )
        ctx.fill(Path(cornerRect), with: .color(axisFill))

        var borders = Path()
        borders.move(to: CGPoint(x: snapHalf(metrics.priceAxisRect.minX), y: 0))
        borders.addLine(to: CGPoint(x: snapHalf(metrics.priceAxisRect.minX), y: metrics.totalSize.height))
        borders.move(to: CGPoint(x: 0, y: snapHalf(metrics.timeAxisRect.minY)))
        borders.addLine(to: CGPoint(x: metrics.totalSize.width, y: snapHalf(metrics.timeAxisRect.minY)))
        ctx.stroke(borders, with: .color(palette.canvasHairline), lineWidth: 1)

        // 1:1 TradingView unified left-aligned baseline across unit header, ticks & all price tags
        let axisTextX = metrics.priceAxisRect.minX + 8
        let axisTagWidth = ChartLayoutMetrics.rightAxisWidth - 5

        // 1:1 TradingView top-right `USDT ⌄` unit header pill
        let unitW: CGFloat = 52
        let unitRect = CGRect(x: axisTextX, y: 5, width: unitW, height: 20)
        ctx.fill(Path(roundedRect: unitRect, cornerRadius: 3.5), with: .color(palette.canvasBg))
        ctx.stroke(Path(roundedRect: unitRect, cornerRadius: 3.5), with: .color(palette.canvasHairline.opacity(0.95)), lineWidth: 1)
        ctx.draw(
            Text("USDT").font(.system(size: 10, weight: .medium)).foregroundStyle(palette.canvasTextPrimary.opacity(0.88)),
            at: CGPoint(x: unitRect.minX + 7, y: unitRect.midY),
            anchor: .leading
        )
        var chev = Path()
        let cx = unitRect.maxX - 9.5, cy = unitRect.midY
        chev.move(to: CGPoint(x: cx - 2.6, y: cy - 1.2))
        chev.addLine(to: CGPoint(x: cx, y: cy + 1.5))
        chev.addLine(to: CGPoint(x: cx + 2.6, y: cy - 1.2))
        ctx.stroke(chev, with: .color(palette.canvasTextSecondary), style: StrokeStyle(lineWidth: 1.1, lineCap: .round, lineJoin: .round))

        // Precompute vertical pill occupancy bands on the right price axis so regular tick numbers NEVER collide/overlap behind badges!
        var blockedPriceBands: [ClosedRange<CGFloat>] = []
        if let hover = controller.hoverPoint, metrics.plotRect.contains(hover), !isReplayPicking {
            let hy = snapHalf(hover.y)
            blockedPriceBands.append((hy - 17)...(hy + 17))
        }
        if replayPayload == nil && replayCutoffTime == nil {
            for alert in priceAlerts where alert.isActive {
                let p = (controller.draggingAlert?.id == alert.id) ? (controller.draggingAlert?.previewPrice ?? alert.targetPrice) : alert.targetPrice
                let ay = mapper.y(forPrice: p)
                if ay >= metrics.plotRect.minY + 4 && ay <= metrics.plotRect.maxY - 4 {
                    blockedPriceBands.append((ay - 16)...(ay + 16))
                }
            }
        }
        if replayPayload == nil, controller.historyWindow == nil, let last = activeBars.last {
            let rawLastY = mapper.y(forPrice: last.close)
            if rawLastY >= 28 && rawLastY <= metrics.plotRect.maxY - 12 {
                let remaining = max(0, Int((last.time + activePeriod.seconds) - now.timeIntervalSince1970))
                let showCountdown = !isBarReplayActive && remaining <= Int(activePeriod.seconds)
                let halfH: CGFloat = showCountdown ? 17.0 : 10.5
                let cy = min(max(rawLastY, 28 + halfH), metrics.plotRect.maxY - halfH - 2)
                let clearance: CGFloat = halfH + 8
                blockedPriceBands.append((cy - clearance)...(cy + clearance))
            } else if let vis = mapper.visibleIndexRange(), vis.upperBound < activeBars.count {
                let ry = mapper.y(forPrice: activeBars[vis.upperBound].close)
                if ry >= 30 && ry <= metrics.plotRect.maxY - 12 {
                    blockedPriceBands.append((ry - 17)...(ry + 17))
                }
            }
        }

        // Dynamic TradingView tick density (~42px vertical cadence -> crisp 20.00 / 200.00 steps, left-aligned, zero overlap!)
        let targetTicks = max(7, min(16, Int(metrics.plotRect.height / 42.0)))
        let ticks = ChartScaleCalculator.niceTicks(
            low: mapper.priceLow,
            high: mapper.priceHigh,
            targetCount: targetTicks,
            isLogScale: mapper.isLogScale
        )
        for price in ticks {
            let y = mapper.y(forPrice: price)
            guard y >= 32 && y <= metrics.plotRect.maxY - 12 else { continue }
            if blockedPriceBands.contains(where: { $0.contains(y) }) { continue }
            if rayTags.contains(where: { abs($0.y - y) < 18 }) { continue }
            let priceStr = PriceFormatter.format(price)
            ctx.draw(
                Text(priceStr)
                    .font(.system(size: axisPriceFontSize(for: priceStr), weight: .regular))
                    .monospacedDigit()
                    .foregroundStyle(palette.canvasTextSecondary),
                at: CGPoint(x: axisTextX, y: y),
                anchor: .leading
            )
        }

        for tick in computeTimeTicks(mapper: mapper, metrics: metrics) {
            ctx.draw(
                Text(tick.text)
                    .font(.system(size: 11, weight: tick.isMajor ? .medium : .regular))
                    .monospacedDigit()
                    .foregroundStyle(tick.isMajor ? palette.canvasTextPrimary : palette.canvasTextSecondary),
                at: CGPoint(x: tick.x, y: metrics.timeAxisRect.midY)
            )
        }

        // 1:1 TradingView right-axis live price badge (square-left flush edge, left-aligned regular typography, crisp dotted line)
        if replayPayload == nil, controller.historyWindow == nil, let last = activeBars.last {
            let rawLastY = mapper.y(forPrice: last.close)
            let lastInPlot = (rawLastY >= 28 && rawLastY <= metrics.plotRect.maxY - 12)
            let (badgeColor, badgeTextColor) = priceBadge(at: activeBars.count - 1)

            if lastInPlot {
                let y = rawLastY
                var dashLine = Path()
                dashLine.move(to: CGPoint(x: 0, y: snapHalf(y)))
                dashLine.addLine(to: CGPoint(x: metrics.plotRect.maxX, y: snapHalf(y)))
                ctx.stroke(dashLine, with: .color(badgeColor.opacity(0.85)), style: StrokeStyle(lineWidth: 1.0, dash: [1.5, 2.5]))

                let remaining = max(0, Int((last.time + activePeriod.seconds) - now.timeIntervalSince1970))
                let showCountdown = !isBarReplayActive && remaining <= Int(activePeriod.seconds)
                let badgeH: CGFloat = showCountdown ? 34 : 21
                let badgeRect = CGRect(
                    x: metrics.priceAxisRect.minX,
                    y: min(max(y - badgeH * 0.5, 28), metrics.plotRect.maxY - badgeH - 2),
                    width: axisTagWidth,
                    height: badgeH
                )
                ctx.fill(tvAxisTagPath(in: badgeRect), with: .color(badgeColor))
                let priceStr = PriceFormatter.format(last.close)
                let pSize = axisPriceFontSize(for: priceStr)
                if showCountdown {
                    ctx.draw(
                        Text(priceStr).font(.system(size: pSize, weight: .regular)).monospacedDigit().foregroundStyle(badgeTextColor),
                        at: CGPoint(x: axisTextX, y: badgeRect.minY + 10.5),
                        anchor: .leading
                    )
                    if drawCountdownInCanvas {
                        let countdown = formatCountdown(remaining)
                        ctx.draw(
                            Text(countdown).font(.system(size: 11.0, weight: .regular)).monospacedDigit().foregroundStyle(badgeTextColor.opacity(0.92)),
                            at: CGPoint(x: axisTextX, y: badgeRect.minY + 24.0),
                            anchor: .leading
                        )
                    }
                } else {
                    ctx.draw(
                        Text(priceStr).font(.system(size: pSize, weight: .regular)).monospacedDigit().foregroundStyle(badgeTextColor),
                        at: CGPoint(x: axisTextX, y: badgeRect.midY),
                        anchor: .leading
                    )
                }
            } else if let vis = mapper.visibleIndexRange(), vis.upperBound < activeBars.count {
                let rightBar = activeBars[vis.upperBound]
                let ry = mapper.y(forPrice: rightBar.close)
                if ry >= 30 && ry <= metrics.plotRect.maxY - 12 {
                    let rColor = priceBadge(at: vis.upperBound).fill
                    let rimCol = rColor.opacity(0.75)
                    let pill = CGRect(x: metrics.priceAxisRect.minX, y: ry - 10, width: axisTagWidth, height: 20)
                    let pStr = PriceFormatter.format(rightBar.close)
                    ctx.fill(tvAxisTagPath(in: pill), with: .color(palette.canvasBg))
                    ctx.stroke(tvAxisTagPath(in: pill), with: .color(rimCol), lineWidth: 1.0)
                    ctx.draw(
                        Text(pStr)
                            .font(.system(size: axisPriceFontSize(for: pStr), weight: .regular))
                            .monospacedDigit()
                            .foregroundStyle(rColor),
                        at: CGPoint(x: axisTextX, y: pill.midY),
                        anchor: .leading
                    )
                }
            }
        }
        return blockedPriceBands
    }

    /// 1:1 TradingView active price alert lines: adaptive monochrome dashed line (black on light bg, white on dark bg)
    /// terminating in a crisp solid triangle pointer (▸) flush against the right price axis, plus clean axis highlight.
    func drawPriceAlerts(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper, metrics: ChartLayoutMetrics) {
        let plot = mapper.plot
        let monoColor: Color = palette.darkCanvas ? .white : .black
        let inverseFg: Color = palette.darkCanvas ? .black : .white

        for alert in priceAlerts where alert.isActive {
            let isDragging = (controller.draggingAlert?.id == alert.id)
            let isHovered = (controller.hoveredAlertId == alert.id)
            let price = isDragging ? (controller.draggingAlert?.previewPrice ?? alert.targetPrice) : alert.targetPrice
            let y = mapper.y(forPrice: price)
            guard y >= plot.minY + 4 && y <= plot.maxY - 4 else { continue }

            let sy = snapHalf(y)
            var line = Path()
            line.move(to: CGPoint(x: plot.minX, y: sy))
            line.addLine(to: CGPoint(x: plot.maxX - 7, y: sy))
            let style = StrokeStyle(lineWidth: (isDragging || isHovered) ? 1.4 : 1.0, dash: [4, 4])
            ctx.stroke(line, with: .color(monoColor.opacity((isDragging || isHovered) ? 0.92 : 0.62)), style: style)

            // 1:1 TradingView crisp right-pointing solid triangle pointer (▸) right before the price axis
            var arrow = Path()
            let tipX = plot.maxX - 1.0
            arrow.move(to: CGPoint(x: tipX, y: sy))
            arrow.addLine(to: CGPoint(x: tipX - 5.5, y: sy - 4.0))
            arrow.addLine(to: CGPoint(x: tipX - 5.5, y: sy + 4.0))
            arrow.closeSubpath()
            ctx.fill(arrow, with: .color(monoColor.opacity((isDragging || isHovered) ? 0.98 : 0.88)))

            // Keep plot ultra-clean at rest (zero noisy orange bell pill); show subtle note pill only on hover or drag
            if isDragging || isHovered {
                let dirGlyph = alert.isAbove ? "↑" : "↓"
                let notePart = alert.note.isEmpty ? "价格报警" : String(alert.note.prefix(16))
                let tagText = "\(dirGlyph) \(notePart)"
                let pillW = CGFloat(tagText.count) * 7.0 + 14
                let pillRect = CGRect(x: plot.maxX - pillW - 12, y: sy - 20, width: pillW, height: 17)
                ctx.fill(Path(roundedRect: pillRect, cornerRadius: 3), with: .color(monoColor.opacity(0.90)))
                ctx.draw(
                    Text(tagText).font(.system(size: 10, weight: .regular)).foregroundStyle(inverseFg),
                    at: CGPoint(x: pillRect.midX, y: pillRect.midY)
                )
            }

            // Right-axis price indicator: clean high-contrast monochrome text at rest (1:1 TV fig 2), solid monochrome tag while dragging/hovering
            let pStr = PriceFormatter.format(price)
            let pSize = axisPriceFontSize(for: pStr)
            let axisTextX = metrics.priceAxisRect.minX + 8
            if isDragging || isHovered {
                let pRect = CGRect(x: metrics.priceAxisRect.minX, y: sy - 10, width: ChartLayoutMetrics.rightAxisWidth - 5, height: 20)
                ctx.fill(tvAxisTagPath(in: pRect), with: .color(monoColor.opacity(0.92)))
                ctx.draw(
                    Text(pStr).font(.system(size: pSize, weight: .regular)).monospacedDigit().foregroundStyle(inverseFg),
                    at: CGPoint(x: axisTextX, y: pRect.midY),
                    anchor: .leading
                )
            } else {
                ctx.draw(
                    Text(pStr).font(.system(size: pSize, weight: .medium)).monospacedDigit().foregroundStyle(monoColor.opacity(0.90)),
                    at: CGPoint(x: axisTextX, y: sy),
                    anchor: .leading
                )
            }
        }
    }

    func drawCrosshairAndMagnet(ctx: inout GraphicsContext, mapper: ChartCoordinateMapper, metrics: ChartLayoutMetrics) {
        if controller.historyTime != nil, !controller.restoringHistory, let open = controller.periodCenterTime {
            let x = snapHalf(mapper.x(atTime: open))
            var line = Path()
            line.move(to: CGPoint(x: x, y: 0))
            line.addLine(to: CGPoint(x: x, y: metrics.allPlotsRect.maxY))
            ctx.stroke(line, with: .color(palette.accent.opacity(0.72)), style: StrokeStyle(lineWidth: 1, dash: [3, 4]))
            if controller.hoverPoint.map({ !metrics.allPlotsRect.contains($0) }) ?? true {
                drawTimeBadge(ctx: &ctx, time: open, x: x, metrics: metrics)
            }
        }
        // Magnet snap ring when drawing/editing (monochrome high-contrast ring)
        if let mag = controller.magnetIndicator, mag.didSnap, let sp = mag.screenPoint, metrics.plotRect.contains(sp) {
            let outer = CGRect(x: sp.x - 5.5, y: sp.y - 5.5, width: 11, height: 11)
            ctx.stroke(Path(ellipseIn: outer), with: .color(palette.canvasTextPrimary), lineWidth: 1.6)
            let inner = CGRect(x: sp.x - 2, y: sp.y - 2, width: 4, height: 4)
            ctx.fill(Path(ellipseIn: inner), with: .color(palette.canvasTextPrimary))
        }

        guard let hover = controller.hoverPoint, metrics.allPlotsRect.contains(hover) else { return }
        let cy = snapHalf(hover.y)
        let inMainPlot = metrics.plotRect.contains(hover)

        // 1:1 TradingView Bar Replay scissor cut line (clamped to real historical bars only while picking cut bar)
        if isReplayPicking {
            let snapT = mapper.time(atX: hover.x)
            let idx = mapper.nearestCandleIndex(atTime: snapT)
            let cx = idx.map { snapHalf(mapper.x(atTime: activeBars[$0].time)) } ?? snapHalf(hover.x)
            let futureRect = CGRect(x: cx, y: 0, width: max(0, metrics.allPlotsRect.maxX - cx), height: metrics.allPlotsRect.height)
            ctx.fill(Path(futureRect), with: .color(palette.canvasBg.opacity(0.62)))
            var cutLine = Path()
            cutLine.move(to: CGPoint(x: cx, y: 0))
            cutLine.addLine(to: CGPoint(x: cx, y: metrics.allPlotsRect.maxY))
            ctx.stroke(cutLine, with: .color(palette.bear), style: StrokeStyle(lineWidth: 1.6))

            let tagRect = CGRect(x: min(max(cx - 48, 6), metrics.plotRect.maxX - 102), y: 12, width: 96, height: 22)
            ctx.fill(Path(roundedRect: tagRect, cornerRadius: 4), with: .color(palette.bear))
            ctx.draw(
                Text("✂ 点击从此回放").font(.system(size: 10.5, weight: .semibold)).foregroundStyle(.white),
                at: CGPoint(x: tagRect.midX, y: tagRect.midY)
            )
            return
        }

        // 1:1 TradingView unbounded time-grid crosshair: vertical line spans main plot AND all sub-panes!
        let snappedPos = round(mapper.barPos(forX: hover.x))
        let snappedTime = mapper.time(atBarPos: snappedPos)
        let cx = snapHalf(mapper.x(forBarPos: snappedPos))

        var vPath = Path()
        vPath.move(to: CGPoint(x: cx, y: 0))
        vPath.addLine(to: CGPoint(x: cx, y: metrics.allPlotsRect.maxY))
        ctx.stroke(vPath, with: .color(palette.canvasTextSecondary.opacity(0.55)), style: StrokeStyle(lineWidth: 1, dash: [4, 4]))

        if inMainPlot {
            var hPath = Path()
            hPath.move(to: CGPoint(x: 0, y: cy))
            hPath.addLine(to: CGPoint(x: metrics.plotRect.maxX, y: cy))
            ctx.stroke(hPath, with: .color(palette.canvasTextSecondary.opacity(0.55)), style: StrokeStyle(lineWidth: 1, dash: [4, 4]))

            // Right-axis hover price badge (1:1 TradingView square-left leading-aligned charcoal tag)
            let hoverPrice = mapper.price(forY: hover.y)
            let hoverStr = PriceFormatter.format(hoverPrice)
            let pRect = CGRect(x: metrics.priceAxisRect.minX, y: cy - 10.5, width: ChartLayoutMetrics.rightAxisWidth - 5, height: 21)
            ctx.fill(tvAxisTagPath(in: pRect), with: .color(palette.crosshairBadgeBg))
            ctx.draw(
                Text(hoverStr).font(.system(size: axisPriceFontSize(for: hoverStr), weight: .regular)).monospacedDigit().foregroundStyle(palette.crosshairBadgeFg),
                at: CGPoint(x: metrics.priceAxisRect.minX + 8, y: pRect.midY),
                anchor: .leading
            )

            // 1:1 TradingView '+' quick-alert button flush against the left edge of the price axis
            if replayPayload == nil && controller.editingSession == nil && controller.draggingAlert == nil {
                let plusRect = ChartAxisPlusButton.rect(forHoverY: hover.y, metrics: metrics)
                let isOverPlus = plusRect.insetBy(dx: -2, dy: -2).contains(hover)
                let bg = isOverPlus ? palette.warn : palette.crosshairBadgeBg
                let fg: Color = isOverPlus ? .white : palette.crosshairBadgeFg
                ctx.fill(Path(roundedRect: plusRect, cornerRadius: 3), with: .color(bg))
                let ring = CGRect(x: plusRect.midX - 5.2, y: plusRect.midY - 5.2, width: 10.4, height: 10.4)
                ctx.stroke(Path(ellipseIn: ring), with: .color(fg.opacity(0.82)), lineWidth: 1.0)
                var plusPath = Path()
                let r: CGFloat = 2.6
                plusPath.move(to: CGPoint(x: plusRect.midX - r, y: plusRect.midY))
                plusPath.addLine(to: CGPoint(x: plusRect.midX + r, y: plusRect.midY))
                plusPath.move(to: CGPoint(x: plusRect.midX, y: plusRect.midY - r))
                plusPath.addLine(to: CGPoint(x: plusRect.midX, y: plusRect.midY + r))
                ctx.stroke(plusPath, with: .color(fg), style: StrokeStyle(lineWidth: 1.2, lineCap: .round))
            }
        } else {
            drawSubPaneCrosshairOverlay(ctx: &ctx, hover: hover, metrics: metrics, mapper: mapper)
        }

        // 1:1 TradingView bottom-axis hover time badge with weekday & full date (works seamlessly into future space!)
        if snappedTime > 0 { drawTimeBadge(ctx: &ctx, time: snappedTime, x: cx, metrics: metrics) }
    }

    private func drawTimeBadge(ctx: inout GraphicsContext, time: Double, x: CGFloat, metrics: ChartLayoutMetrics) {
        let text = PriceFormatter.shanghaiWeekdayBadge(epochSeconds: time, period: activePeriod)
        let width: CGFloat = activePeriod.seconds >= 86_400 ? 114 : 146
        let rect = CGRect(x: min(max(x - width * 0.5, 2), metrics.plotRect.maxX - width - 2),
                          y: metrics.timeAxisRect.minY + 3, width: width, height: 20)
        ctx.fill(Path(roundedRect: rect, cornerRadius: 3), with: .color(palette.crosshairBadgeBg))
        ctx.draw(Text(text).font(.system(size: 10.5, weight: .medium)).monospacedDigit()
            .foregroundStyle(palette.crosshairBadgeFg), at: CGPoint(x: rect.midX, y: rect.midY))
    }

}

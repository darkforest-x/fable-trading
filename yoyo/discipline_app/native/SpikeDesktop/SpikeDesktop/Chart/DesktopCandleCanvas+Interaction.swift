import AppKit
import SwiftUI

extension DesktopCandleCanvas {
    // MARK: - Overlay UI Chrome

    @ViewBuilder
    func topLeftOverlayLegend(mapper: ChartCoordinateMapper?) -> some View {
        let baseSym = PriceFormatter.shortSymbol(symbol)
        let displaySym = replayPayload?.symbol ?? "\(baseSym)USDT Perpetual Swap Contract"
        let cloudGroupActive = config.wrappedValue.showCloud || config.wrappedValue.showMondayFib || config.wrappedValue.showTrendline
        let activeIndicatorCount: Int = {
            var n = 0
            if replayPayload == nil { n += 1 } // 月首周 1.618 V1.5
            n += 1 // SPIKE 云带 V1.9
            if replayPayload == nil && (config.wrappedValue.showPlaybookModelsV3 || (!config.wrappedValue.showPlaybookModels && !config.wrappedValue.showPlaybookModelsV1)) { n += 1 }
            if replayPayload == nil && config.wrappedValue.showPlaybookModels { n += 1 }
            if replayPayload == nil && config.wrappedValue.showPlaybookModelsV1 { n += 1 }
            if config.wrappedValue.showAverages { n += 1 }
            if config.wrappedValue.showOrderSignalV3 { n += 1 }
            if config.wrappedValue.showMomentumV1 { n += 1 }
            n += pineResults.count
            return n
        }()

        VStack(alignment: .leading, spacing: 6) {
            // 1:1 TradingView transparent header row: 18px coin icon + regular 14.5pt title (zero OHLC clutter)
            HStack(spacing: 7) {
                CoinAvatarView(symbol: symbol, size: 18)
                Text("\(displaySym) · \(activePeriod.tvLabel) · \(replayPayload?.source ?? "OKX")")
                    .font(.system(size: 14.5, weight: .regular))
                    .foregroundStyle(palette.darkCanvas ? Color(hex: 0xB2B5BE) : palette.canvasTextPrimary)
                    .lineLimit(1)
            }

            // 1:1 TradingView ultra-clean text-only indicator rows matching user's exact screenshot
            if config.wrappedValue.indicatorsExpanded {
                VStack(alignment: .leading, spacing: 5) {
                    if replayPayload == nil {
                        IndicatorLegendRow(
                            title: "月首周 1.618 V1.5",
                            active: config.wrappedValue.showMonthFib,
                            palette: palette,
                            onSettings: { onOpenIndicatorSettings(.monthFib) }
                        ) {
                            config.wrappedValue.showMonthFib.toggle()
                        }
                    }
                    let cloudTf = indicatorSettings.cloudV19.planTimeframe
                    let cloudTitle: String = {
                        guard cloudTf != .h12 else { return "SPIKE 云带 V1.9" }
                        return indicatorSettings.cloudV19.lock12HCloudDirection
                            ? "SPIKE 云带 V1.9 · 12H/\(cloudTf.label)"
                            : "SPIKE 云带 V1.9 · 纯\(cloudTf.label)"
                    }()
                    IndicatorLegendRow(
                        title: cloudTitle,
                        active: cloudGroupActive,
                        palette: palette,
                        onSettings: { onOpenIndicatorSettings(.cloudV19) }
                    ) {
                        let next = !cloudGroupActive
                        config.wrappedValue.showCloud = next
                        config.wrappedValue.showMondayFib = next
                        config.wrappedValue.showTrendline = next
                    }
                    if replayPayload == nil {
                        let anyLegacyOn = config.wrappedValue.showPlaybookModels || config.wrappedValue.showPlaybookModelsV1
                        if config.wrappedValue.showPlaybookModelsV3 || !anyLegacyOn {
                            let scopeTag = PlaybookModelV3Engine.rangeScope(for: activePeriod).rawValue
                            let filterSummary = indicatorSettings.playbookV3.enabledModelSummary
                            let scoreTag = indicatorSettings.playbookV3.minDisplayScore > 0 ? " · >=\(indicatorSettings.playbookV3.minDisplayScore)" : ""
                            IndicatorLegendRow(
                                title: "SPIKE V3.0 (\(filterSummary) · \(scopeTag)\(scoreTag))",
                                active: config.wrappedValue.showPlaybookModelsV3,
                                palette: palette,
                                onSettings: { onOpenIndicatorSettings(.playbookV3) }
                            ) {
                                config.wrappedValue.showPlaybookModelsV3.toggle()
                            }
                        }
                        if config.wrappedValue.showPlaybookModels {
                            IndicatorLegendRow(
                                title: "SPIKE 模型标注 V2.0 (M1–M4 · 历史版)",
                                active: true,
                                palette: palette
                            ) {
                                config.wrappedValue.showPlaybookModels.toggle()
                            }
                        }
                        if config.wrappedValue.showPlaybookModelsV1 {
                            IndicatorLegendRow(
                                title: "SPIKE 模型标注 V1.0 (M1/M3 · 初代版)",
                                active: true,
                                palette: palette
                            ) {
                                config.wrappedValue.showPlaybookModelsV1.toggle()
                            }
                        }
                    }
                    if config.wrappedValue.showAverages {
                        IndicatorLegendRow(
                            title: "双均线 V1.1",
                            active: true,
                            palette: palette,
                            onSettings: { onOpenIndicatorSettings(.dualMA) }
                        ) {
                            config.wrappedValue.showAverages.toggle()
                        }
                    }
                    if config.wrappedValue.showOrderSignalV3 {
                        IndicatorLegendRow(
                            title: "做单指标 V3.0 (正式版)",
                            active: true,
                            palette: palette,
                            onSettings: { onOpenIndicatorSettings(.orderSignalV3) }
                        ) {
                            config.wrappedValue.showOrderSignalV3.toggle()
                        }
                    }
                    if config.wrappedValue.showMomentumV1 {
                        let ms = indicatorSettings.momentumV1
                        IndicatorLegendRow(
                            title: "动能指标 1.0 (\(ms.maType.label) \(ms.maLength))",
                            active: true,
                            palette: palette,
                            onSettings: { onOpenIndicatorSettings(.momentumV1) }
                        ) {
                            config.wrappedValue.showMomentumV1.toggle()
                        }
                    }
                    ForEach(pineResults) { res in
                        let suffix = res.error != nil ? "（语法提示）" : ""
                        IndicatorLegendRow(
                            title: "\(res.title)\(suffix)",
                            active: res.error == nil,
                            palette: palette,
                            onEdit: { onEditPineScript(res.scriptId) }
                        ) {
                            onTogglePineScript(res.scriptId)
                        }
                    }
                }
                .transition(.opacity.combined(with: .move(edge: .top)))
            }

            // 1:1 TradingView left-aligned square collapse/expand pill ([ ⌃ ] / [ ⌄ N ])
            IndicatorLegendToggleButton(
                expanded: config.wrappedValue.indicatorsExpanded,
                count: activeIndicatorCount,
                palette: palette
            ) {
                withAnimation(.easeOut(duration: 0.16)) {
                    config.wrappedValue.indicatorsExpanded.toggle()
                }
            }
        }
        .animation(.easeOut(duration: 0.16), value: config.wrappedValue.indicatorsExpanded)
        .padding(.leading, 12)
        .padding(.top, 9)
    }

    func historyLoadingBadge(metrics: ChartLayoutMetrics) -> some View {
        HStack(spacing: 5) {
            ProgressView()
                .controlSize(.mini)
                .scaleEffect(0.75)
            Text("加载历史 K 线…")
                .font(.system(size: 10.5, weight: .medium))
                .foregroundStyle(palette.canvasTextSecondary)
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 4)
        .background(palette.canvasBg.opacity(0.92))
        .overlay(RoundedRectangle(cornerRadius: 5).stroke(palette.canvasHairline, lineWidth: 1))
        .clipShape(RoundedRectangle(cornerRadius: 5))
        .shadow(color: Color.black.opacity(0.08), radius: 3, y: 1)
        .offset(x: 12, y: max(10, metrics.plotRect.maxY - 34))
        .allowsHitTesting(false)
    }

    func ohlcSpan(_ label: String, _ value: Double, _ valueColor: Color) -> some View {
        HStack(spacing: 1.5) {
            Text(label)
                .font(.system(size: 11))
                .foregroundStyle(palette.canvasTextMuted)
            Text(PriceFormatter.format(value))
                .font(.system(size: 11.5))
                .monospacedDigit()
                .foregroundStyle(valueColor)
        }
    }

    func jumpToLatestButton(metrics: ChartLayoutMetrics) -> some View {
        Button {
            controller.jumpToLatestKeepingSpacing()
        } label: {
            Image(systemName: "chevron.right.2")
                .font(.system(size: 11, weight: .bold))
                .foregroundStyle(palette.canvasTextPrimary)
                .frame(width: 28, height: 28)
                .background(palette.canvasBg.opacity(0.95))
                .overlay(Circle().stroke(palette.canvasHairline, lineWidth: 1))
                .clipShape(Circle())
                .shadow(color: Color.black.opacity(0.14), radius: 4, y: 2)
        }
        .buttonStyle(.plain)
        .position(x: metrics.plotRect.maxX - 24, y: metrics.plotRect.maxY - 24)
        .help("回到最新 K 线 (End)")
    }

    func bottomRightScaleControls(metrics: ChartLayoutMetrics) -> some View {
        let activeBg = palette.darkCanvas ? Color.white.opacity(0.14) : Color.black.opacity(0.08)
        return HStack(spacing: 2) {
            Button {
                controller.isLogScale.toggle()
                if controller.autoScale {
                    controller.manualDomain = nil
                }
            } label: {
                Text("L")
                    .font(.system(size: 11, weight: controller.isLogScale ? .medium : .regular))
                    .foregroundStyle(controller.isLogScale ? palette.canvasTextPrimary : palette.canvasTextMuted)
                    .frame(width: 22, height: 18)
                    .background(controller.isLogScale ? activeBg : Color.clear)
                    .clipShape(RoundedRectangle(cornerRadius: 3))
            }
            .buttonStyle(.plain)
            .help("切换对数价格坐标 (Log)")

            Button {
                if controller.autoScale {
                    ensureManualDomainCaptured(metrics: metrics)
                } else {
                    controller.resetAutoScale()
                }
            } label: {
                Text("自动")
                    .font(.system(size: 10.5, weight: controller.autoScale ? .medium : .regular))
                    .foregroundStyle(controller.autoScale ? palette.canvasTextPrimary : palette.canvasTextMuted)
                    .padding(.horizontal, 5)
                    .frame(height: 18)
                    .background(controller.autoScale ? activeBg : Color.clear)
                    .clipShape(RoundedRectangle(cornerRadius: 3))
            }
            .buttonStyle(.plain)
            .help("切换纵轴自动适配 (双击右侧价格轴复位)")
        }
        .position(x: metrics.priceAxisRect.midX, y: metrics.timeAxisRect.midY)
    }

    func replayBanner(_ replay: StrategyBacktestCandlesPayload) -> some View {
        let t = replay.backtestTrade
        let pnl = t.pnl ?? 0
        let ret = t.returnPct ?? 0
        let periods = StrategyTrackInfo.allowedReplayPeriods(for: replay.track, isPaper: replay.backtestTrade.isPaper)

        return HStack(spacing: 8) {
            Text("\(replay.track) · #\(t.id)")
                .font(.system(size: 11, weight: .semibold))
                .foregroundStyle(.white)
            Text(String(format: "%+.1fU (%+.2f%%)", pnl, ret))
                .font(.system(size: 11, weight: .bold))
                .monospacedDigit()
                .foregroundStyle(pnl >= 0 ? Color(hex: 0x34D399) : Color(hex: 0xFB7185))

            HStack(spacing: 2) {
                ForEach(periods) { p in
                    let sel = (p.rawValue == replay.bar)
                    Button {
                        onReplayPeriodChange(p)
                    } label: {
                        Text(p.label)
                            .font(.system(size: 10, weight: sel ? .bold : .medium))
                            .monospacedDigit()
                            .foregroundStyle(sel ? Color.black : .white.opacity(0.78))
                            .padding(.horizontal, 5)
                            .padding(.vertical, 2)
                            .background(sel ? Color.white : Color.white.opacity(0.12))
                            .clipShape(RoundedRectangle(cornerRadius: 3))
                    }
                    .buttonStyle(.plain)
                }
            }

            Button {
                onStartStrategyAutoPlay()
            } label: {
                HStack(spacing: 3) {
                    Image(systemName: "play.fill")
                        .font(.system(size: 8.5))
                    Text("自动播放")
                        .font(.system(size: 10.5, weight: .semibold))
                }
                .foregroundStyle(.black)
                .padding(.horizontal, 8)
                .padding(.vertical, 3)
                .background(Color.white)
                .clipShape(RoundedRectangle(cornerRadius: 4))
            }
            .buttonStyle(.plain)

            Button {
                onExitReplay()
            } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 10, weight: .bold))
                    .foregroundStyle(.white.opacity(0.85))
                    .frame(width: 22, height: 22)
                    .background(Color.white.opacity(0.14))
                    .clipShape(RoundedRectangle(cornerRadius: 4))
            }
            .buttonStyle(.plain)
            .help("退出策略回放")
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 5)
        .background(Color(hex: 0x16171C).opacity(0.94))
        .overlay(RoundedRectangle(cornerRadius: 6).stroke(Color.white.opacity(0.14), lineWidth: 1))
        .clipShape(RoundedRectangle(cornerRadius: 6))
        .shadow(color: Color.black.opacity(0.28), radius: 10, y: 4)
    }

    func monthLevelsText() -> String {
        let ready = monthRanges.filter { r in
            guard r.isValid else { return false }
            if let cutoff = replayCutoffTime {
                return (r.readyMs / 1000.0) <= cutoff
            }
            return true
        }
        if let last = ready.sorted(by: { $0.startMs < $1.startMs }).last {
            return "月首周 1.618  \(PriceFormatter.format(last.upper)) / \(PriceFormatter.format(last.lower))"
        }
        return replayCutoffTime != nil ? "月首周 1.618  回放时点未成区" : "月首周 1.618"
    }

    func mondayLevelsText() -> String {
        if let m = mondayLevels, m.isReady {
            return "周一 1.618    \(PriceFormatter.format(m.upper)) / \(PriceFormatter.format(m.lower))"
        }
        return replayCutoffTime != nil ? "周一 1.618    回放时点未成区" : "周一 1.618"
    }

    func trendlineLegendText() -> String {
        if let seg = activeTrendline, isTrendlineFocusMode {
            return "4H 事件趋势线  \(PriceFormatter.format(seg.aPrice)) → \(PriceFormatter.format(seg.bPrice))"
        }
        if !cloudV19.trendlines.isEmpty {
            let liveCount = cloudV19.trendlines.filter(\.isLive).count
            let histCount = cloudV19.trendlines.count - liveCount
            if let live = cloudV19.trendlines.last(where: \.isLive) {
                return "4H 主趋势线  \(PriceFormatter.format(live.aPrice)) → \(PriceFormatter.format(live.bPrice))" + (histCount > 0 ? " (含\(histCount)条历史)" : "")
            }
            return "4H 主趋势线  \(histCount)条历史淡线"
        }
        if let seg = activeTrendline {
            let tag = seg.eventCandleMs != nil ? "4H 事件趋势线" : "4H 阻力趋势线"
            return "\(tag)  \(PriceFormatter.format(seg.aPrice)) → \(PriceFormatter.format(seg.bPrice))"
        }
        if replayCutoffTime != nil {
            return "4H 主趋势线  回放时点暂无有效线"
        }
        if trendlineStatus == "unavailable" {
            switch trendlineReason {
            case "stale_scan", "stale_4h_data":
                return "4H 主趋势线  整点扫描中…"
            case "insufficient_4h_history", "gap_in_4h_window":
                return "4H 主趋势线  4H 历史不足"
            default:
                return "4H 主趋势线  暂未就绪"
            }
        }
        if trendlineStatus == "ready" {
            return "4H 主趋势线  当前无有效阻力线"
        }
        return "4H 主趋势线  计算中…"
    }

    // MARK: - Event Callbacks & Drawing State Machine

    func effectiveMagnetParams(modifiers: NSEvent.ModifierFlags, allowSnap: Bool = true) -> (enabled: Bool, threshold: CGFloat) {
        guard allowSnap else { return (false, 22) }
        if modifiers.contains(.command) {
            return magnetMode.isEnabled ? (false, 22) : (true, 22)
        }
        switch magnetMode {
        case .off: return (false, 22)
        case .weak: return (true, 22)
        case .strong: return (true, 10_000)
        }
    }

    func computeDrawingPoint(
        cursor: CGPoint,
        origin: DrawingPoint?,
        modifiers: NSEvent.ModifierFlags,
        mapper: ChartCoordinateMapper
    ) -> MagnetSnapResult {
        var targetCursor = cursor
        if modifiers.contains(.shift), let origin {
            let originPt = CGPoint(x: mapper.x(atTime: origin.time), y: mapper.y(forPrice: origin.price))
            targetCursor = ChartMagnet.shiftConstrain(from: originPt, to: cursor)
        }
        let mag = effectiveMagnetParams(modifiers: modifiers, allowSnap: activeTool != .zoomIn)
        return ChartMagnet.snapWithInfo(cursor: targetCursor, mapper: mapper, enabled: mag.enabled, threshold: mag.threshold)
    }

    func makeCallbacks(metrics: ChartLayoutMetrics) -> ChartEventCallbacks {
        let curBars = activeBars
        let curPeriod = activePeriod

        return ChartEventCallbacks(
            onHover: { pt, mods in
                controller.hoverPoint = pt
                controller.hoverModifiers = mods
                guard let pt, metrics.plotRect.contains(pt),
                      let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars) else {
                    controller.hoveredDrawingId = nil
                    controller.magnetIndicator = nil
                    return
                }
                if replayPayload == nil && activeTool == .select {
                    controller.hoveredAlertId = DrawingHitTest.hitTestPriceAlert(point: pt, alerts: priceAlerts, mapper: mapper)?.id
                    if controller.hoveredAlertId == nil && config.wrappedValue.showDrawings && !drawingsLocked {
                        controller.hoveredDrawingId = DrawingHitTest.hitTest(point: pt, drawings: drawings, mapper: mapper)?.drawingId
                    } else {
                        controller.hoveredDrawingId = nil
                    }
                    controller.magnetIndicator = nil
                } else if replayPayload == nil && activeTool != .select {
                    controller.hoveredAlertId = nil
                    controller.hoveredDrawingId = nil
                    let origin = controller.draftDrawing?.points.last
                    controller.magnetIndicator = computeDrawingPoint(cursor: pt, origin: origin, modifiers: mods, mapper: mapper)
                } else {
                    controller.hoveredAlertId = nil
                    controller.hoveredDrawingId = nil
                    controller.magnetIndicator = nil
                }
            },
            onPan: { dx, dy in
                controller.glide = nil
                let nextOffset = ChartPanMath.pannedOffset(
                    current: controller.rightOffsetBars,
                    deltaX: dx,
                    spacing: controller.spacing,
                    barCount: curBars.count,
                    plotWidth: metrics.plotRect.width
                )
                controller.rightOffsetBars = nextOffset
                if !controller.autoScale && dy != 0 {
                    if let cur = controller.manualDomain {
                        controller.manualDomain = cur.shifted(deltaY: dy, plotHeight: metrics.plotRect.height, isLog: controller.isLogScale)
                    }
                }
                if replayPayload == nil {
                    checkLoadMoreHistory(plotWidth: metrics.plotRect.width)
                }
            },
            onPanEnd: { vx in
                let bounds = ChartPanMath.bounds(spacing: controller.spacing, barCount: curBars.count, plotWidth: metrics.plotRect.width)
                controller.glide = ChartGlide(
                    originOffset: controller.rightOffsetBars,
                    pixelSpeedX: vx,
                    spacing: controller.spacing,
                    lower: bounds.lower,
                    upper: bounds.upper
                )
                if controller.glide == nil {
                    checkLoadMoreHistory(plotWidth: metrics.plotRect.width)
                }
            },
            onZoomTime: { factor, anchorX in
                controller.glide = nil
                guard let first = curBars.first?.time, let last = curBars.last?.time else { return }
                let totalSpan = CGFloat((last - first) / curPeriod.seconds)
                let oldSpacing = controller.spacing
                let newSpacing = min(ChartLayoutMetrics.maxSpacing, max(ChartLayoutMetrics.minSpacing, oldSpacing * factor))
                guard newSpacing != oldSpacing else { return }
                let oldRightPos = totalSpan + controller.rightOffsetBars
                let anchorBarPos = oldRightPos - (metrics.plotRect.maxX - anchorX) / oldSpacing
                let newRightPos = anchorBarPos + (metrics.plotRect.maxX - anchorX) / newSpacing
                controller.spacing = newSpacing
                controller.rightOffsetBars = ChartPanMath.clampOffset(
                    newRightPos - totalSpan,
                    spacing: newSpacing,
                    barCount: curBars.count,
                    plotWidth: metrics.plotRect.width
                )
                checkLoadMoreHistory(plotWidth: metrics.plotRect.width)
            },
            onZoomPriceAxis: { factor in
                ensureManualDomainCaptured(metrics: metrics)
                if let cur = controller.manualDomain {
                    controller.manualDomain = cur.scaled(by: factor, isLog: controller.isLogScale)
                }
            },
            onResizeSubPane: { kind, deltaY in
                let current = config.wrappedValue.subPaneHeights[kind] ?? kind.defaultHeight
                let next = min(ChartLayoutMetrics.maxSubPaneHeight, max(ChartLayoutMetrics.minSubPaneHeight, current - deltaY))
                config.wrappedValue.subPaneHeights[kind] = next
            },
            onDoubleClickPriceAxis: {
                controller.resetAutoScale()
            },
            onDoubleClickTimeAxis: {
                controller.resetSpacingDefault()
            },
            onDoubleClickPlot: { pt in
                guard replayPayload == nil, !drawingsLocked, config.wrappedValue.showDrawings,
                      let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars),
                      let hit = DrawingHitTest.hitTest(point: pt, drawings: drawings, mapper: mapper),
                      let item = drawings.first(where: { $0.id == hit.drawingId }) else {
                    return false
                }
                if item.type == .fib {
                    onSelectDrawing(item.id)
                    onOpenFibSettings(item.id)
                    return true
                }
                if item.type == .text {
                    onSelectDrawing(item.id)
                    onEditTextDrawing(item)
                    return true
                }
                return false
            },
            onResetToLatest: {
                controller.resetToLatest(plotWidth: metrics.plotRect.width, barCount: curBars.count)
            },
            onDrawingPointerDown: { point, mods in
                handleDrawingPointerDown(at: point, modifiers: mods, metrics: metrics)
            },
            onDrawingPointerDrag: { point, mods in
                handleDrawingPointerDrag(at: point, modifiers: mods, metrics: metrics)
            },
            onDrawingPointerUp: { point, didDrag, mods in
                handleDrawingPointerUp(at: point, didDrag: didDrag, modifiers: mods, metrics: metrics)
            },
            onTryBeginEditDrawing: { point in
                handleTryBeginEditDrawing(at: point, metrics: metrics)
            },
            onEditDrawingDrag: { point, mods in
                handleEditDrawingDrag(at: point, modifiers: mods, metrics: metrics)
            },
            onEditDrawingEnd: {
                if let dragAlert = controller.draggingAlert {
                    controller.draggingAlert = nil
                    onUpdatePriceAlert(dragAlert.id, dragAlert.previewPrice)
                }
                if controller.editingSession != nil {
                    controller.editingSession = nil
                    controller.magnetIndicator = nil
                    onPersistDrawings()
                }
            },
            onClearSelection: {
                controller.quickMeasure = nil
                if controller.selectedDrawingId != nil {
                    onSelectDrawing(nil)
                }
            },
            onQuickMeasureStart: { point in
                guard let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars) else { return }
                let mag = effectiveMagnetParams(modifiers: [])
                let snapped = ChartMagnet.snapPoint(cursor: point, mapper: mapper, enabled: mag.enabled, threshold: mag.threshold)
                controller.quickMeasure = (snapped, snapped)
            },
            onQuickMeasureDrag: { point in
                guard var qm = controller.quickMeasure,
                      let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars) else { return }
                let mag = effectiveMagnetParams(modifiers: [])
                qm.end = ChartMagnet.snapPoint(cursor: point, mapper: mapper, enabled: mag.enabled, threshold: mag.threshold)
                controller.quickMeasure = qm
            },
            onQuickMeasureEnd: {
                // Keep quick measure visible until user clicks or presses Escape (TradingView style)
            },
            onStepSymbol: onStepSymbol,
            onQuickSymbolType: onQuickSymbolType,
            onQuickPeriodDigit: onQuickPeriodDigit,
            onQuickScreenshot: onQuickScreenshot,
            onShortcutTool: onShortcutTool,
            onQuickHLineAtCursor: {
                guard replayPayload == nil,
                      let hover = controller.hoverPoint,
                      let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars) else { return }
                let pt = DrawingPoint(time: mapper.time(atX: hover.x), price: max(1e-9, mapper.price(forY: hover.y)))
                onCommitDrawing(ChartDrawingItem(id: UUID().uuidString, type: .hline, points: [pt]))
            },
            onQuickAlertAtCursor: {
                guard replayPayload == nil else { return }
                if let hover = controller.hoverPoint,
                   let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars) {
                    onAddPriceAlert(max(1e-9, mapper.price(forY: hover.y)))
                } else if let last = activeBars.last {
                    onAddPriceAlert(last.close)
                }
            },
            onToggleFlag: {
                guard replayPayload == nil else { return }
                onToggleFlag()
            },
            onPickReplayCutPoint: { pt in
                guard let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars),
                      let idx = mapper.nearestCandleIndex(atTime: mapper.time(atX: pt.x)) else { return }
                onPickReplayCutIndex(idx)
            },
            onBarReplayTogglePlay: onBarReplayTogglePlay,
            onBarReplayStepForward: onBarReplayStepForward,
            onClickAxisPlus: { y in
                guard replayPayload == nil,
                      let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars) else { return }
                onAddPriceAlert(max(1e-9, mapper.price(forY: y)))
            },
            onDeleteSelectedDrawing: {
                onDeleteDrawing(controller.selectedDrawingId)
            },
            onEscapeTool: {
                controller.quickMeasure = nil
                controller.magnetIndicator = nil
                if controller.draftDrawing != nil {
                    controller.draftDrawing = nil
                } else if activeTool != .select {
                    onEscapeTool()
                } else if controller.selectedDrawingId != nil {
                    onSelectDrawing(nil)
                }
            },
            onBuildContextMenu: { point in
                buildContextMenuActions(at: point, metrics: metrics)
            }
        )
    }

    func handleDrawingPointerDown(at point: CGPoint, modifiers: NSEvent.ModifierFlags, metrics: ChartLayoutMetrics) {
        guard activeTool != .select,
              let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars) else { return }
        if replayPayload != nil && activeTool != .zoomIn && activeTool != .measure { return }
        if activeTool == .measure {
            controller.quickMeasure = nil
        }
        let origin = controller.draftDrawing?.points.last
        let snap = computeDrawingPoint(cursor: point, origin: origin, modifiers: modifiers, mapper: mapper)
        controller.magnetIndicator = snap

        if activeTool == .text {
            controller.draftDrawing = nil
            controller.magnetIndicator = nil
            onRequestTextAnnotation(snap.point)
            return
        }

        if activeTool == .long || activeTool == .short {
            controller.draftDrawing = nil
            controller.magnetIndicator = nil
            let pts = makeDefaultPositionPoints(type: activeTool, entry: snap.point, mapper: mapper)
            onCommitDrawing(ChartDrawingItem(id: UUID().uuidString, type: activeTool, points: pts))
            return
        }

        if activeTool.requiredPoints == 1 {
            controller.draftDrawing = nil
            controller.magnetIndicator = nil
            onCommitDrawing(ChartDrawingItem(id: UUID().uuidString, type: activeTool, points: [snap.point]))
            return
        }

        if var draft = controller.draftDrawing, draft.type == activeTool {
            draft.points.append(snap.point)
            if draft.points.count >= activeTool.requiredPoints {
                controller.draftDrawing = nil
                controller.magnetIndicator = nil
                if activeTool == .zoomIn {
                    applyBoxZoom(p0: draft.points[0], p1: draft.points[1], mapper: mapper, metrics: metrics)
                } else if activeTool == .measure {
                    // 1:1 TradingView ruler: pin as temporary overlay independent of "hide drawings" eye toggle, return to crosshair
                    controller.quickMeasure = (draft.points[0], draft.points[1])
                    onEscapeTool()
                } else {
                    onCommitDrawing(ChartDrawingItem(
                        id: UUID().uuidString,
                        type: activeTool,
                        points: draft.points,
                        extendRight: activeTool == .ray ? true : nil
                    ))
                }
            } else {
                controller.draftDrawing = draft
            }
        } else {
            controller.draftDrawing = (activeTool, [snap.point])
        }
    }

    func handleDrawingPointerDrag(at point: CGPoint, modifiers: NSEvent.ModifierFlags, metrics: ChartLayoutMetrics) {
        guard activeTool != .select,
              let draft = controller.draftDrawing,
              draft.type == activeTool,
              let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars) else { return }
        if replayPayload != nil && activeTool != .zoomIn && activeTool != .measure { return }
        let snap = computeDrawingPoint(cursor: point, origin: draft.points.last, modifiers: modifiers, mapper: mapper)
        controller.magnetIndicator = snap
    }

    func handleDrawingPointerUp(at point: CGPoint, didDrag: Bool, modifiers: NSEvent.ModifierFlags, metrics: ChartLayoutMetrics) {
        guard activeTool != .select,
              var draft = controller.draftDrawing,
              draft.type == activeTool,
              draft.points.count == 1,
              activeTool.requiredPoints == 2,
              let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars) else { return }
        if replayPayload != nil && activeTool != .zoomIn && activeTool != .measure { return }

        // Zoom-In tool: single click without drag zooms 1.6x around cursor (1:1 TradingView).
        if activeTool == .zoomIn && !didDrag {
            controller.draftDrawing = nil
            controller.magnetIndicator = nil
            applyPointZoom(anchorX: point.x, factor: 1.6, metrics: metrics)
            onEscapeTool()
            return
        }

        // Click-release without dragging leaves the first anchor active so the user can move and click the 2nd point.
        guard didDrag else { return }

        let snap = computeDrawingPoint(cursor: point, origin: draft.points.first, modifiers: modifiers, mapper: mapper)
        draft.points.append(snap.point)
        controller.draftDrawing = nil
        controller.magnetIndicator = nil
        if activeTool == .zoomIn {
            applyBoxZoom(p0: draft.points[0], p1: draft.points[1], mapper: mapper, metrics: metrics)
        } else if activeTool == .measure {
            controller.quickMeasure = (draft.points[0], draft.points[1])
            onEscapeTool()
        } else {
            onCommitDrawing(ChartDrawingItem(
                id: UUID().uuidString,
                type: activeTool,
                points: draft.points,
                extendRight: activeTool == .ray ? true : nil
            ))
        }
    }

    func applyPointZoom(anchorX: CGFloat, factor: CGFloat, metrics: ChartLayoutMetrics) {
        controller.glide = nil
        guard let first = activeBars.first?.time, let last = activeBars.last?.time else { return }
        let totalSpan = CGFloat((last - first) / activePeriod.seconds)
        let oldSpacing = controller.spacing
        let newSpacing = min(ChartLayoutMetrics.maxSpacing, max(ChartLayoutMetrics.minSpacing, oldSpacing * factor))
        guard newSpacing != oldSpacing else { return }
        let oldRightPos = totalSpan + controller.rightOffsetBars
        let anchorBarPos = oldRightPos - (metrics.plotRect.maxX - anchorX) / oldSpacing
        let newRightPos = anchorBarPos + (metrics.plotRect.maxX - anchorX) / newSpacing
        controller.spacing = newSpacing
        controller.rightOffsetBars = ChartPanMath.clampOffset(
            newRightPos - totalSpan,
            spacing: newSpacing,
            barCount: activeBars.count,
            plotWidth: metrics.plotRect.width
        )
    }

    func applyBoxZoom(p0: DrawingPoint, p1: DrawingPoint, mapper: ChartCoordinateMapper, metrics: ChartLayoutMetrics) {
        controller.glide = nil
        let x0 = mapper.x(atTime: p0.time), x1 = mapper.x(atTime: p1.time)
        let y0 = mapper.y(forPrice: p0.price), y1 = mapper.y(forPrice: p1.price)
        let pxW = abs(x1 - x0)
        let pxH = abs(y1 - y0)

        if pxW < 14 && pxH < 14 {
            applyPointZoom(anchorX: (x0 + x1) * 0.5, factor: 1.6, metrics: metrics)
            onEscapeTool()
            return
        }

        if let first = activeBars.first?.time, let last = activeBars.last?.time {
            let tMin = min(p0.time, p1.time)
            let tMax = max(p0.time, p1.time)
            let spanBars = max(4.0, CGFloat((tMax - tMin) / activePeriod.seconds))
            let newSpacing = min(
                ChartLayoutMetrics.maxSpacing,
                max(ChartLayoutMetrics.minSpacing, metrics.plotRect.width * 0.94 / spanBars)
            )
            let totalSpan = CGFloat((last - first) / activePeriod.seconds)
            let tMaxPos = CGFloat((tMax - first) / activePeriod.seconds)
            let padBars = (metrics.plotRect.width * 0.03) / newSpacing
            controller.spacing = newSpacing
            controller.rightOffsetBars = ChartPanMath.clampOffset(
                (tMaxPos + padBars) - totalSpan,
                spacing: newSpacing,
                barCount: activeBars.count,
                plotWidth: metrics.plotRect.width
            )
        }

        let pMin = min(p0.price, p1.price)
        let pMax = max(p0.price, p1.price)
        if pxH >= 18 && pMax > pMin {
            let pad = (pMax - pMin) * 0.06
            controller.manualDomain = ChartPriceDomain(low: max(1e-9, pMin - pad), high: pMax + pad)
            controller.autoScale = false
        }
        onEscapeTool()
    }

    func handleTryBeginEditDrawing(at point: CGPoint, metrics: ChartLayoutMetrics) -> Bool {
        guard replayPayload == nil,
              let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars) else {
            return false
        }
        // Priority 1: Dragging an active K-line price alert line up/down to adjust target price
        if let alert = DrawingHitTest.hitTestPriceAlert(point: point, alerts: priceAlerts, mapper: mapper) {
            controller.draggingAlert = (alert.id, alert.targetPrice)
            onSelectDrawing(nil)
            return true
        }
        // Priority 2: Selecting / editing a user drawing handle or body (disabled when all drawings are locked)
        guard config.wrappedValue.showDrawings,
              !drawingsLocked,
              let hit = DrawingHitTest.hitTest(point: point, drawings: drawings, mapper: mapper),
              let item = drawings.first(where: { $0.id == hit.drawingId }) else {
            return false
        }
        onSelectDrawing(hit.drawingId)
        controller.editingSession = DrawingEditSession(
            drawingId: hit.drawingId,
            part: hit.part,
            initialPoints: item.points,
            anchorTime: mapper.time(atX: point.x),
            anchorPrice: max(1e-9, mapper.price(forY: point.y))
        )
        return true
    }

    func handleEditDrawingDrag(at point: CGPoint, modifiers: NSEvent.ModifierFlags, metrics: ChartLayoutMetrics) {
        guard let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars) else { return }

        if var dragAlert = controller.draggingAlert {
            dragAlert.previewPrice = max(1e-9, mapper.price(forY: point.y))
            controller.draggingAlert = dragAlert
            return
        }

        guard let session = controller.editingSession,
              var item = drawings.first(where: { $0.id == session.drawingId }) else { return }

        switch session.part {
        case .handle(let idx):
            if (item.type == .long || item.type == .short), item.points.count >= 3 {
                let isLong = (item.type == .long)
                let snap = computeDrawingPoint(cursor: point, origin: nil, modifiers: modifiers, mapper: mapper)
                controller.magnetIndicator = snap
                let eps = max(item.points[0].price * 0.0005, 1e-8)

                switch idx {
                case 0: // Entry left handle: adjusts entry price & start time cleanly
                    let newEntry = snap.point.price
                    item.points[0] = DrawingPoint(time: min(snap.point.time, item.points[1].time - activePeriod.seconds * 2), price: newEntry)
                    if isLong {
                        if item.points[1].price <= newEntry + eps { item.points[1].price = newEntry * 1.01 }
                        if item.points[2].price >= newEntry - eps { item.points[2].price = max(1e-9, newEntry * 0.99) }
                    } else {
                        if item.points[1].price >= newEntry - eps { item.points[1].price = max(1e-9, newEntry * 0.99) }
                        if item.points[2].price <= newEntry + eps { item.points[2].price = newEntry * 1.01 }
                    }
                case 1: // TP edge handle (vertical only, direction-enforced)
                    let entryP = item.points[0].price
                    item.points[1].price = isLong
                        ? max(entryP + eps, snap.point.price)
                        : max(1e-9, min(entryP - eps, snap.point.price))
                case 2: // SL edge handle (vertical only, direction-enforced)
                    let entryP = item.points[0].price
                    item.points[2].price = isLong
                        ? max(1e-9, min(entryP - eps, snap.point.price))
                        : max(entryP + eps, snap.point.price)
                case 3: // Right width handle (horizontal only)
                    let minRight = item.points[0].time + activePeriod.seconds * 2
                    let nextT = max(minRight, mapper.time(atX: point.x))
                    item.points[1].time = nextT
                    item.points[2].time = nextT
                default:
                    break
                }
                onUpdateDrawing(item, false)
                return
            }

            guard idx >= 0 && idx < item.points.count else { return }
            let otherOrigin: DrawingPoint? = (item.points.count >= 2) ? item.points[idx == 0 ? 1 : 0] : nil
            let snap = computeDrawingPoint(cursor: point, origin: otherOrigin, modifiers: modifiers, mapper: mapper)
            controller.magnetIndicator = snap
            item.points[idx] = snap.point
            onUpdateDrawing(item, false)

        case .body:
            controller.magnetIndicator = nil
            let curT = mapper.time(atX: point.x)
            let curP = max(1e-9, mapper.price(forY: point.y))
            let dt = curT - session.anchorTime
            let dp = curP - session.anchorPrice
            let ratio = curP / max(1e-9, session.anchorPrice)
            item.points = session.initialPoints.map { orig in
                let nextP = mapper.isLogScale ? max(1e-9, orig.price * ratio) : max(1e-9, orig.price + dp)
                return DrawingPoint(time: orig.time + dt, price: nextP)
            }
            onUpdateDrawing(item, false)
        }
    }

    func buildContextMenuActions(at point: CGPoint, metrics: ChartLayoutMetrics) -> ChartContextMenuActions? {
        guard let mapper = buildMapper(metrics: metrics, rightOffset: controller.rightOffsetBars) else { return nil }
        let cursorPrice = max(1e-9, mapper.price(forY: point.y))
        let cursorTime = mapper.time(atX: point.x)
        let hitAlert = replayPayload == nil ? DrawingHitTest.hitTestPriceAlert(point: point, alerts: priceAlerts, mapper: mapper) : nil
        let hit = (replayPayload == nil && config.wrappedValue.showDrawings && !drawingsLocked)
            ? DrawingHitTest.hitTest(point: point, drawings: drawings, mapper: mapper)
            : nil
        let hitItem = hit.flatMap { h in drawings.first { $0.id == h.drawingId } }

        return ChartContextMenuActions(
            cursorPrice: cursorPrice,
            isLogScale: controller.isLogScale,
            isAutoScale: controller.autoScale,
            hitDrawingId: hitItem?.id,
            hitDrawingIsTrend: hitItem?.type == .trend,
            hitDrawingExtendRight: hitItem?.extendRight == true,
            hitAlertId: hitAlert?.id,
            hitAlertPrice: hitAlert?.targetPrice,
            onAddAlertAtCursor: {
                guard replayPayload == nil else { return }
                onAddPriceAlert(cursorPrice)
            },
            onAddConditionAlert: {
                guard replayPayload == nil else { return }
                onAddPriceAlert(-1)
            },
            onDeleteHitAlert: { id in onDeletePriceAlert(id) },
            onAddHLineAtCursor: {
                guard replayPayload == nil else { return }
                onCommitDrawing(ChartDrawingItem(id: UUID().uuidString, type: .hline, points: [DrawingPoint(time: cursorTime, price: cursorPrice)]))
            },
            onCopyCursorPrice: {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(PriceFormatter.format(cursorPrice), forType: .string)
            },
            onToggleLogScale: {
                controller.isLogScale.toggle()
                if controller.autoScale { controller.manualDomain = nil }
            },
            onToggleAutoScale: {
                if controller.autoScale {
                    ensureManualDomainCaptured(metrics: metrics)
                } else {
                    controller.resetAutoScale()
                }
            },
            onResetView: {
                controller.resetToLatest(plotWidth: metrics.plotRect.width, barCount: activeBars.count)
            },
            onClearDrawings: onClearDrawings,
            onDeleteHitDrawing: { id in onDeleteDrawing(id) },
            onToggleHitExtendRight: { id in
                guard var target = drawings.first(where: { $0.id == id }) else { return }
                target.extendRight = !(target.extendRight == true)
                onUpdateDrawing(target, true)
            },
            onOpenChartSettings: onOpenChartSettings
        )
    }

    func snapHalf(_ v: CGFloat) -> CGFloat { floor(v) + 0.5 }

    func formatCountdown(_ sec: Int) -> String {
        let h = sec / 3600
        let m = (sec % 3600) / 60
        let s = sec % 60
        if h > 0 { return String(format: "%02d:%02d:%02d", h, m, s) }
        return String(format: "%02d:%02d", m, s)
    }
}

private struct IndicatorLegendRow: View {
    let title: String
    let active: Bool
    let palette: TerminalPalette
    var onSettings: (() -> Void)? = nil
    var onEdit: (() -> Void)? = nil
    let action: () -> Void

    @State private var isHovered = false

    var body: some View {
        let fg: Color = {
            if palette.darkCanvas {
                return active ? Color(hex: 0x9397A3) : Color(hex: 0x6A6E7A)
            }
            return active ? palette.canvasTextSecondary : palette.canvasTextMuted.opacity(0.68)
        }()

        return HStack(spacing: 5) {
            Button(action: action) {
                HStack(spacing: 7) {
                    Text(title)
                        .font(.system(size: 12.5, weight: .regular))
                        .foregroundStyle(isHovered ? palette.canvasTextPrimary : fg)
                        .lineLimit(1)
                    LegendEyeGlyph(hidden: !active, color: isHovered ? palette.canvasTextPrimary : (active ? fg.opacity(0.80) : palette.canvasTextPrimary.opacity(0.88)))
                        .frame(width: 19, height: 14)
                        .opacity(isHovered || !active ? 1 : 0)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)

            if let onSettings {
                Button(action: onSettings) {
                    Image(systemName: "gearshape")
                        .font(.system(size: 12, weight: .regular))
                        .foregroundStyle(isHovered ? palette.canvasTextPrimary : palette.canvasTextMuted)
                        .frame(width: 19, height: 17)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .opacity(isHovered ? 1 : 0)
                .fastTooltip("设置参数与样式", edge: .trailing, darkChrome: palette.darkChrome)
            }

            if let onEdit {
                Button(action: onEdit) {
                    Image(systemName: "curlybraces")
                        .font(.system(size: 9.5, weight: .medium))
                        .foregroundStyle(isHovered ? palette.canvasTextPrimary : palette.canvasTextMuted)
                        .frame(width: 16, height: 14)
                }
                .buttonStyle(.plain)
                .opacity(isHovered ? 1 : 0)
                .fastTooltip("在 Pine 编辑器中修改脚本", edge: .trailing, darkChrome: palette.darkChrome)
            }
        }
        .padding(.vertical, 1)
        .onHover { isHovered = $0 }
    }
}

/// 1:1 TradingView sleek almond eye / slashed-eye vector icon beside legend indicator names.
private struct LegendEyeGlyph: View {
    let hidden: Bool
    let color: Color

    var body: some View {
        Canvas { ctx, size in
            let w = size.width, h = size.height
            let midY = h * 0.5
            let st = StrokeStyle(lineWidth: 1.25, lineCap: .round, lineJoin: .round)

            // Wide sleek TradingView almond contour (cubic bezier so corners taper crisply instead of looking bulbous)
            var eye = Path()
            eye.move(to: CGPoint(x: 1.2, y: midY))
            eye.addCurve(
                to: CGPoint(x: w - 1.2, y: midY),
                control1: CGPoint(x: w * 0.28, y: midY - h * 0.42),
                control2: CGPoint(x: w * 0.72, y: midY - h * 0.42)
            )
            eye.addCurve(
                to: CGPoint(x: 1.2, y: midY),
                control1: CGPoint(x: w * 0.72, y: midY + h * 0.42),
                control2: CGPoint(x: w * 0.28, y: midY + h * 0.42)
            )
            ctx.stroke(eye, with: .color(color), style: st)

            let pr: CGFloat = min(2.45, h * 0.20)
            ctx.stroke(
                Path(ellipseIn: CGRect(x: w * 0.5 - pr, y: midY - pr, width: pr * 2, height: pr * 2)),
                with: .color(color),
                style: st
            )

            if hidden {
                // Crisp TradingView diagonal slash protruding slightly past the almond edges
                var sl = Path()
                sl.move(to: CGPoint(x: 3.0, y: h - 1.0))
                sl.addLine(to: CGPoint(x: w - 3.0, y: 1.0))
                ctx.stroke(sl, with: .color(color), style: StrokeStyle(lineWidth: 1.35, lineCap: .round))
            }
        }
    }
}

/// 1:1 TradingView left-aligned indicator collapse/expand square button ([ ⌃ ] / [ ⌄ N ]).
private struct IndicatorLegendToggleButton: View {
    let expanded: Bool
    let count: Int
    let palette: TerminalPalette
    let action: () -> Void

    @State private var isHovered = false

    var body: some View {
        Button(action: action) {
            HStack(spacing: 4) {
                Image(systemName: expanded ? "chevron.up" : "chevron.down")
                    .font(.system(size: 9.5, weight: .semibold))
                if !expanded {
                    Text("\(count)")
                        .font(.system(size: 11.5, weight: .medium))
                        .monospacedDigit()
                }
            }
            .foregroundStyle(isHovered ? palette.canvasTextPrimary : palette.canvasTextSecondary)
            .frame(minWidth: expanded ? 28 : 38, minHeight: 22)
            .padding(.horizontal, expanded ? 0 : 6)
            .background(
                RoundedRectangle(cornerRadius: 4, style: .continuous)
                    .fill(palette.darkCanvas ? Color(hex: 0x0C0D11) : palette.canvasBg)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 4, style: .continuous)
                    .stroke(isHovered ? palette.canvasTextSecondary.opacity(0.85) : (palette.darkCanvas ? Color(hex: 0x2B2F3A) : palette.canvasHairline), lineWidth: 1)
            )
            .contentShape(RoundedRectangle(cornerRadius: 4, style: .continuous))
        }
        .buttonStyle(.plain)
        .onHover { isHovered = $0 }
        .help(expanded ? "收起左上角指标列表" : "展开左上角指标列表 (\(count))")
    }
}

/// TradingView-exact notched ribbon flag silhouette (vertical left bar + crisp V-notch on right).
struct FlagRibbonShape: Shape {
    func path(in rect: CGRect) -> Path {
        var p = Path()
        p.move(to: CGPoint(x: rect.minX, y: rect.minY))
        p.addLine(to: CGPoint(x: rect.maxX, y: rect.minY))
        p.addLine(to: CGPoint(x: rect.minX + rect.width * 0.68, y: rect.midY))
        p.addLine(to: CGPoint(x: rect.maxX, y: rect.maxY))
        p.addLine(to: CGPoint(x: rect.minX, y: rect.maxY))
        p.closeSubpath()
        return p
    }
}

/// Chart header flag button right beside symbol title (1:1 TradingView).
/// Left-click toggles current flag; right-click opens 5-color flag picker.
private struct SymbolFlagHeaderButton: View {
    let flag: SymbolFlagColor?
    let palette: TerminalPalette
    let onToggle: () -> Void
    let onSelectColor: (SymbolFlagColor?) -> Void

    @State private var isHovered = false

    var body: some View {
        Button(action: onToggle) {
            FlagRibbonShape()
                .fill(flag.map { Color(hex: $0.hex) } ?? (isHovered ? palette.canvasTextSecondary : palette.canvasTextMuted.opacity(0.52)))
                .frame(width: 13, height: 14)
                .frame(width: 24, height: 22)
                .background(isHovered ? palette.canvasHairline.opacity(0.65) : Color.clear)
                .clipShape(RoundedRectangle(cornerRadius: 4))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .onHover { isHovered = $0 }
        .contextMenu {
            ForEach(SymbolFlagColor.allCases) { c in
                Button {
                    onSelectColor(c)
                } label: {
                    HStack {
                        Text("\(c.title)")
                        if flag == c { Image(systemName: "checkmark") }
                    }
                }
            }
            if flag != nil {
                Divider()
                Button("取消标签", role: .destructive) {
                    onSelectColor(nil)
                }
            }
        }
        .help(flag == nil ? "添加到标签列表 (⌥Return，右键选颜色)" : "已加入\(flag!.title) (单击取消，右键换色)")
    }
}

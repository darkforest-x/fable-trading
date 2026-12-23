import AppKit
import SwiftUI

struct ChartContextMenuActions {
    let cursorPrice: Double
    let isLogScale: Bool
    let isAutoScale: Bool
    let hitDrawingId: String?
    let hitDrawingIsTrend: Bool
    let hitDrawingExtendRight: Bool
    let hitAlertId: Int?
    let hitAlertPrice: Double?
    let onAddAlertAtCursor: () -> Void
    let onAddConditionAlert: () -> Void
    let onDeleteHitAlert: (Int) -> Void
    let onAddHLineAtCursor: () -> Void
    let onCopyCursorPrice: () -> Void
    let onToggleLogScale: () -> Void
    let onToggleAutoScale: () -> Void
    let onResetView: () -> Void
    let onClearDrawings: () -> Void
    let onDeleteHitDrawing: (String) -> Void
    let onToggleHitExtendRight: (String) -> Void
    let onOpenChartSettings: () -> Void
    var structureAction: (title: String, perform: () -> Void)?
    var chartLimit: ChartLimitChoice?
}

/// Geometry for the chart's price action menu.
enum ChartAxisPlusButton {
    static let width: CGFloat = 18
    static let height: CGFloat = 20

    /// 1:1 TradingView '+' quick-alert button flush against the left edge of the price axis.
    static func rect(forHoverY y: CGFloat, metrics: ChartLayoutMetrics) -> CGRect {
        let cy = min(max(y, metrics.plotRect.minY + 12), metrics.plotRect.maxY - 12)
        return CGRect(
            x: metrics.priceAxisRect.minX - width - 1,
            y: cy - height * 0.5,
            width: width,
            height: height
        )
    }
}

struct ChartEventCallbacks {
    var onHover: (_ point: CGPoint?, _ modifiers: NSEvent.ModifierFlags) -> Void
    var onPan: (_ dx: CGFloat, _ dy: CGFloat) -> Void
    var onPanEnd: (_ velocityX: CGFloat) -> Void
    var onZoomTime: (_ factor: CGFloat, _ anchorX: CGFloat) -> Void
    var onZoomPriceAxis: (_ factor: Double) -> Void
    var onResizeSubPane: (_ kind: ChartSubPaneKind, _ deltaY: CGFloat) -> Void = { _, _ in }
    var onDoubleClickPriceAxis: () -> Void
    var onDoubleClickTimeAxis: () -> Void
    var onDoubleClickPlot: (_ point: CGPoint) -> Bool
    var onResetToLatest: () -> Void

    // Drawing creation & editing
    var onDrawingPointerDown: (_ point: CGPoint, _ modifiers: NSEvent.ModifierFlags) -> Void
    var onDrawingPointerDrag: (_ point: CGPoint, _ modifiers: NSEvent.ModifierFlags) -> Void
    var onDrawingPointerUp: (_ point: CGPoint, _ didDrag: Bool, _ modifiers: NSEvent.ModifierFlags) -> Void

    // Hit-test selection & handle/body editing in select mode
    var onTryBeginEditDrawing: (_ point: CGPoint) -> Bool
    var onEditDrawingDrag: (_ point: CGPoint, _ modifiers: NSEvent.ModifierFlags) -> Void
    var onEditDrawingEnd: (CGPoint) -> Void
    var onClearSelection: () -> Void

    // Shift+Drag quick ruler
    var onQuickMeasureStart: (_ point: CGPoint) -> Void
    var onQuickMeasureDrag: (_ point: CGPoint) -> Void
    var onQuickMeasureEnd: () -> Void

    // Keyboard & context menu
    var onStepSymbol: (_ delta: Int) -> Void
    var onQuickSymbolType: (_ initialChar: String) -> Void
    var onQuickPeriodDigit: (_ digit: String) -> Void
    var onQuickScreenshot: () -> Void
    var onShortcutTool: (_ tool: DrawingToolType) -> Void
    var onQuickHLineAtCursor: () -> Void
    var onQuickAlertAtCursor: () -> Void
    var onToggleFlag: () -> Void
    var onPickReplayCutPoint: (_ point: CGPoint) -> Void
    var onBarReplayTogglePlay: () -> Void
    var onBarReplayStepForward: () -> Void
    var onDeleteSelectedDrawing: () -> Void
    var onEscapeTool: () -> Void
    var onBuildContextMenu: (_ point: CGPoint) -> ChartContextMenuActions?
}

/// Captures native macOS mouse, trackpad scroll/pinch, axis drag, context menus,
/// and TradingView-grade window-wide keyboard navigation with top-left flipped coordinates.
struct AppKitChartEventBridge: NSViewRepresentable {
    var isDrawingToolActive: Bool
    var isHoveringDrawing: Bool
    var isHoveringProtection: Bool
    var isReplayMode: Bool
    var isReplayPicking: Bool
    var isBarReplayActive: Bool
    var isKeyboardCaptureSuspended: Bool
    var invertTrackpadHorizontal: Bool
    var subPaneSpecs: [(kind: ChartSubPaneKind, height: CGFloat)]
    var callbacks: ChartEventCallbacks

    func makeNSView(context: Context) -> ChartEventNSView {
        let view = ChartEventNSView()
        view.callbacks = callbacks
        view.isDrawingToolActive = isDrawingToolActive
        view.isHoveringProtection = isHoveringProtection
        view.isHoveringDrawing = isHoveringDrawing
        view.isReplayMode = isReplayMode
        view.isReplayPicking = isReplayPicking
        view.isBarReplayActive = isBarReplayActive
        view.isKeyboardCaptureSuspended = isKeyboardCaptureSuspended
        view.invertTrackpadHorizontal = invertTrackpadHorizontal
        view.subPaneSpecs = subPaneSpecs
        return view
    }

    func updateNSView(_ nsView: ChartEventNSView, context: Context) {
        nsView.callbacks = callbacks
        nsView.isDrawingToolActive = isDrawingToolActive
        nsView.isHoveringProtection = isHoveringProtection
        nsView.isHoveringDrawing = isHoveringDrawing
        nsView.isReplayMode = isReplayMode
        nsView.isReplayPicking = isReplayPicking
        nsView.isBarReplayActive = isBarReplayActive
        nsView.isKeyboardCaptureSuspended = isKeyboardCaptureSuspended
        nsView.invertTrackpadHorizontal = invertTrackpadHorizontal
        let changed = nsView.subPaneSpecs.count != subPaneSpecs.count || zip(nsView.subPaneSpecs, subPaneSpecs).contains { $0.kind != $1.kind || abs($0.height - $1.height) > 0.5 }
        nsView.subPaneSpecs = subPaneSpecs
        if changed {
            nsView.window?.invalidateCursorRects(for: nsView)
        }
    }
}

final class ChartEventNSView: NSView {
    var callbacks: ChartEventCallbacks?
    var isDrawingToolActive = false
    var isReplayMode = false
    var isReplayPicking = false
    var isBarReplayActive = false
    var isKeyboardCaptureSuspended = false
    var subPaneSpecs: [(kind: ChartSubPaneKind, height: CGFloat)] = []
    var isHoveringProtection = false {
        didSet {
            if oldValue != isHoveringProtection, draggingMode == nil {
                window?.invalidateCursorRects(for: self)
            }
        }
    }
    var isHoveringDrawing = false {
        didSet {
            if oldValue != isHoveringDrawing, draggingMode == nil {
                window?.invalidateCursorRects(for: self)
            }
        }
    }
    var invertTrackpadHorizontal = false

    override var isFlipped: Bool { true }
    override var acceptsFirstResponder: Bool { true }

    private var trackingArea: NSTrackingArea?
    private var keyMonitor: Any?
    private var draggingMode: DragMode?
    private var mouseDownPoint: CGPoint = .zero
    private var lastPoint: CGPoint = .zero
    private var currentHover: CGPoint?
    private var isHoveringAxisPlus = false {
        didSet {
            if oldValue != isHoveringAxisPlus, draggingMode == nil {
                window?.invalidateCursorRects(for: self)
            }
        }
    }
    private var didMoveBeyondClick = false
    private var recentMoves: [(t: TimeInterval, dx: CGFloat)] = []
    private var activeMenuActions: ChartContextMenuActions?

    deinit {
        if let keyMonitor { NSEvent.removeMonitor(keyMonitor) }
    }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        if let existing = keyMonitor {
            NSEvent.removeMonitor(existing)
            keyMonitor = nil
        }
        guard window != nil else { return }
        keyMonitor = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] event in
            guard let self, let win = self.window, win.isKeyWindow, !self.isKeyboardCaptureSuspended else {
                return event
            }
            // Never steal keystrokes while a text field / search input is actively focused.
            if let fr = win.firstResponder, fr is NSText || fr is NSTextView || fr is NSTextField {
                return event
            }
            return self.handleChartKeyDown(event) ? nil : event
        }
    }

    override func viewWillMove(toWindow newWindow: NSWindow?) {
        if newWindow == nil, let existing = keyMonitor {
            NSEvent.removeMonitor(existing)
            keyMonitor = nil
        }
        super.viewWillMove(toWindow: newWindow)
    }

    private var currentMetrics: ChartLayoutMetrics {
        ChartLayoutMetrics(size: bounds.size, subPaneSpecs: subPaneSpecs)
    }

    private enum DragMode {
        case plotPan
        case subPanePan
        case subPaneResize(ChartSubPaneKind)
        case priceAxisScale
        case timeAxisScale
        case drawingCreate
        case drawingEdit
        case quickMeasure
    }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if let existing = trackingArea { removeTrackingArea(existing) }
        let options: NSTrackingArea.Options = [.activeAlways, .inVisibleRect, .mouseMoved, .mouseEnteredAndExited]
        let area = NSTrackingArea(rect: bounds, options: options, owner: self, userInfo: nil)
        addTrackingArea(area)
        trackingArea = area
    }

    override func resetCursorRects() {
        let metrics = currentMetrics
        addCursorRect(metrics.priceAxisRect, cursor: .resizeUpDown)
        addCursorRect(metrics.timeAxisRect, cursor: .resizeLeftRight)
        if isHoveringProtection {
            addCursorRect(metrics.plotRect, cursor: .resizeUpDown)
        } else if isHoveringAxisPlus || (!isDrawingToolActive && isHoveringDrawing) {
            addCursorRect(metrics.plotRect, cursor: .pointingHand)
        } else {
            addCursorRect(metrics.plotRect, cursor: .crosshair)
        }
        for pane in metrics.subPanes {
            addCursorRect(pane.plotRect, cursor: .crosshair)
            addCursorRect(pane.dividerHitRect, cursor: .resizeUpDown)
        }
    }

    override func mouseMoved(with event: NSEvent) {
        let p = convert(event.locationInWindow, from: nil)
        currentHover = p
        let metrics = currentMetrics
        if !isReplayMode && metrics.plotRect.contains(p) {
            let plusRect = ChartAxisPlusButton.rect(forHoverY: p.y, metrics: metrics).insetBy(dx: -3, dy: -3)
            isHoveringAxisPlus = plusRect.contains(p)
        } else {
            isHoveringAxisPlus = false
        }
        callbacks?.onHover(p, event.modifierFlags)
    }

    override func mouseExited(with event: NSEvent) {
        currentHover = nil
        isHoveringAxisPlus = false
        callbacks?.onHover(nil, event.modifierFlags)
    }

    override func mouseDown(with event: NSEvent) {
        window?.makeFirstResponder(self)
        let p = convert(event.locationInWindow, from: nil)
        let metrics = currentMetrics

        // Priority 0: Dragging a sub-pane top divider to resize sub-pane height
        if let dividerKind = metrics.hitTestDivider(at: p) {
            mouseDownPoint = p
            lastPoint = p
            didMoveBeyondClick = false
            draggingMode = .subPaneResize(dividerKind)
            NSCursor.resizeUpDown.push()
            return
        }

        // Bar Replay scissor cut-point pick takes highest priority on plot click
        if isReplayPicking && metrics.allPlotsRect.contains(p) {
            callbacks?.onPickReplayCutPoint(p)
            return
        }

        // Direct click on the canvas-rendered '+' price-axis action button
        if !isReplayMode && metrics.plotRect.contains(p) {
            let plusRect = ChartAxisPlusButton.rect(forHoverY: p.y, metrics: metrics).insetBy(dx: -3, dy: -3)
            if plusRect.contains(p) {
                if let actions = callbacks?.onBuildContextMenu(p) {
                    if actions.chartLimit != nil {
                        let menu = NSMenu(title: "价位操作")
                        activeMenuActions = actions
                        addLimitItems(to: menu, actions: actions)
                        addAlertItem(to: menu, actions: actions)
                        NSMenu.popUpContextMenu(menu, with: event, for: self)
                    } else {
                        actions.onAddAlertAtCursor()
                    }
                }
                return
            }
        }

        if event.clickCount == 2 {
            if metrics.priceAxisRect.contains(p) {
                callbacks?.onDoubleClickPriceAxis()
                return
            } else if metrics.timeAxisRect.contains(p) {
                callbacks?.onDoubleClickTimeAxis()
                return
            } else if metrics.plotRect.contains(p) && !isDrawingToolActive {
                if callbacks?.onDoubleClickPlot(p) == true {
                    return
                }
            }
        }

        mouseDownPoint = p
        lastPoint = p
        didMoveBeyondClick = false
        recentMoves.removeAll(keepingCapacity: true)

        if metrics.priceAxisRect.contains(p) {
            draggingMode = .priceAxisScale
        } else if metrics.timeAxisRect.contains(p) {
            draggingMode = .timeAxisScale
        } else if metrics.subPane(containing: p) != nil {
            draggingMode = .subPanePan
            NSCursor.closedHand.push()
        } else if metrics.plotRect.contains(p) {
            if isDrawingToolActive {
                draggingMode = .drawingCreate
                callbacks?.onDrawingPointerDown(p, event.modifierFlags)
            } else if event.modifierFlags.contains(.shift) {
                draggingMode = .quickMeasure
                callbacks?.onQuickMeasureStart(p)
            } else if callbacks?.onTryBeginEditDrawing(p) == true {
                draggingMode = .drawingEdit
                NSCursor.closedHand.push()
            } else {
                callbacks?.onClearSelection()
                draggingMode = .plotPan
                NSCursor.closedHand.push()
            }
        } else {
            draggingMode = nil
        }
    }

    override func mouseDragged(with event: NSEvent) {
        let p = convert(event.locationInWindow, from: nil)
        callbacks?.onHover(p, event.modifierFlags)
        let dx = p.x - lastPoint.x
        let dy = p.y - lastPoint.y
        lastPoint = p
        if !didMoveBeyondClick && hypot(p.x - mouseDownPoint.x, p.y - mouseDownPoint.y) > 5.5 {
            didMoveBeyondClick = true
        }

        switch draggingMode {
        case .plotPan:
            recentMoves.append((event.timestamp, dx))
            recentMoves.removeAll { event.timestamp - $0.t > 0.08 }
            callbacks?.onPan(dx, dy)
        case .subPanePan:
            recentMoves.append((event.timestamp, dx))
            recentMoves.removeAll { event.timestamp - $0.t > 0.08 }
            callbacks?.onPan(dx, 0)
        case .subPaneResize(let kind):
            callbacks?.onResizeSubPane(kind, dy)
        case .priceAxisScale:
            let factor = exp(Double(dy) / 225.0)
            callbacks?.onZoomPriceAxis(factor)
        case .timeAxisScale:
            let metrics = currentMetrics
            let factor = exp(dx / 240.0)
            callbacks?.onZoomTime(factor, metrics.plotRect.maxX - 40)
        case .drawingCreate:
            if didMoveBeyondClick {
                callbacks?.onDrawingPointerDrag(p, event.modifierFlags)
            }
        case .drawingEdit:
            callbacks?.onEditDrawingDrag(p, event.modifierFlags)
        case .quickMeasure:
            callbacks?.onQuickMeasureDrag(p)
        case .none:
            break
        }
    }

    override func mouseUp(with event: NSEvent) {
        let p = convert(event.locationInWindow, from: nil)
        switch draggingMode {
        case .plotPan, .subPanePan:
            NSCursor.pop()
            // TradingView mouse drag stops accurately where released; only a very brisk fling (> 850 px/s) triggers brief glide.
            let recent = recentMoves.filter { event.timestamp - $0.t <= 0.06 }
            if recent.count >= 2, let firstT = recent.first?.t, let lastT = recent.last?.t, lastT > firstT {
                let totalDx = recent.reduce(CGFloat(0)) { $0 + $1.dx }
                let vx = totalDx / CGFloat(lastT - firstT)
                if abs(vx) > 850 {
                    callbacks?.onPanEnd(vx)
                }
            }
        case .subPaneResize:
            NSCursor.pop()
        case .drawingCreate:
            callbacks?.onDrawingPointerUp(p, didMoveBeyondClick, event.modifierFlags)
        case .drawingEdit:
            NSCursor.pop()
            callbacks?.onEditDrawingEnd(p)
        case .quickMeasure:
            callbacks?.onQuickMeasureEnd()
        case .priceAxisScale, .timeAxisScale, .none:
            break
        }
        draggingMode = nil
        didMoveBeyondClick = false
        recentMoves.removeAll()
    }

    override func scrollWheel(with event: NSEvent) {
        let p = convert(event.locationInWindow, from: nil)
        let metrics = currentMetrics

        // Scrolling over the right price axis zooms vertical price scale (TradingView weighted cadence).
        if metrics.priceAxisRect.contains(p) {
            let dy = event.hasPreciseScrollingDeltas ? event.scrollingDeltaY * 0.004 : event.scrollingDeltaY * 0.045
            if abs(dy) > 0.001 {
                callbacks?.onZoomPriceAxis(exp(Double(-dy)))
            }
            return
        }

        let anchorX = min(max(p.x, metrics.plotRect.minX), metrics.plotRect.maxX)

        if event.hasPreciseScrollingDeltas {
            // macOS trackpad delivers high-gain precise deltas + long momentum tails; calibrate to match TradingView weight.
            let rawDx = event.scrollingDeltaX
            let dx = invertTrackpadHorizontal ? -rawDx : rawDx
            let dy = event.scrollingDeltaY
            let isMomentum = !event.momentumPhase.isEmpty

            if abs(dx) >= abs(dy) * 1.15 {
                let gain: CGFloat = isMomentum ? 0.28 : 0.56
                let scaledDx = dx * gain
                let threshold: CGFloat = isMomentum ? 0.45 : 0.18
                if abs(scaledDx) > threshold {
                    callbacks?.onPan(scaledDx, 0)
                }
            } else if !isMomentum && abs(dy) > abs(dx) * 1.25 && abs(dy) > 0.5 {
                let factor = min(1.07, max(0.93, exp(dy * 0.0036)))
                callbacks?.onZoomTime(factor, anchorX)
            }
        } else {
            if event.modifierFlags.contains(.shift) {
                let dx = (event.scrollingDeltaY != 0 ? event.scrollingDeltaY : event.scrollingDeltaX) * 11.0
                if abs(dx) > 0.1 {
                    callbacks?.onPan(dx, 0)
                }
            } else {
                let delta = event.scrollingDeltaY != 0 ? event.scrollingDeltaY : event.scrollingDeltaX
                if abs(delta) > 0.01 {
                    let factor = min(1.12, max(0.88, exp(delta * 0.042)))
                    callbacks?.onZoomTime(factor, anchorX)
                }
            }
        }
    }

    override func magnify(with event: NSEvent) {
        let p = convert(event.locationInWindow, from: nil)
        let metrics = currentMetrics
        let anchorX = min(max(p.x, metrics.plotRect.minX), metrics.plotRect.maxX)
        let factor = max(0.82, min(1.22, 1.0 + event.magnification * 0.65))
        callbacks?.onZoomTime(factor, anchorX)
    }

    override func menu(for event: NSEvent) -> NSMenu? {
        let p = convert(event.locationInWindow, from: nil)
        let inMainPlot = currentMetrics.plotRect.contains(p)
        guard let actions = callbacks?.onBuildContextMenu(p) else { return nil }
        activeMenuActions = actions

        let menu = NSMenu(title: "图表菜单")

        if inMainPlot {
            if let alertId = actions.hitAlertId {
                let pLabel = actions.hitAlertPrice.map { PriceFormatter.format($0) } ?? ""
                let delAlert = NSMenuItem(title: "删除价格报警 (\(pLabel))", action: #selector(handleDeleteHitAlert(_:)), keyEquivalent: "")
                delAlert.target = self
                delAlert.representedObject = alertId
                menu.addItem(delAlert)
                menu.addItem(.separator())
            }

            if let hitId = actions.hitDrawingId {
                let del = NSMenuItem(title: "删除此画线", action: #selector(handleDeleteHitDrawing(_:)), keyEquivalent: "")
                del.target = self
                del.representedObject = hitId
                menu.addItem(del)

                if actions.hitDrawingIsTrend {
                    let ext = NSMenuItem(
                        title: actions.hitDrawingExtendRight ? "取消向右延长射线" : "开启向右延长射线",
                        action: #selector(handleToggleHitExtend(_:)),
                        keyEquivalent: ""
                    )
                    ext.target = self
                    ext.representedObject = hitId
                    menu.addItem(ext)
                }
                menu.addItem(.separator())
            }

            addLimitItems(to: menu, actions: actions)
            addAlertItem(to: menu, actions: actions)

            let addCondAlert = NSMenuItem(
                title: "添加条件信号报警（勾叉 ✓× / 趋势线）…",
                action: #selector(handleAddConditionAlert),
                keyEquivalent: ""
            )
            addCondAlert.target = self
            menu.addItem(addCondAlert)

            if let action = actions.structureAction {
                let item = NSMenuItem(title: action.title, action: #selector(handleStructure), keyEquivalent: "")
                item.target = self
                menu.addItem(item)
            }
            let addHLine = NSMenuItem(
                title: "在此价位添加水平线 (\(PriceFormatter.format(actions.cursorPrice)))",
                action: #selector(handleAddHLine),
                keyEquivalent: ""
            )
            addHLine.target = self
            menu.addItem(addHLine)

            let copyPrice = NSMenuItem(
                title: "复制价位 \(PriceFormatter.format(actions.cursorPrice))",
                action: #selector(handleCopyPrice),
                keyEquivalent: ""
            )
            copyPrice.target = self
            menu.addItem(copyPrice)

            menu.addItem(.separator())
        }

        let logItem = NSMenuItem(title: "对数坐标 (Log)", action: #selector(handleToggleLog), keyEquivalent: "")
        logItem.state = actions.isLogScale ? .on : .off
        logItem.target = self
        menu.addItem(logItem)

        let autoItem = NSMenuItem(title: "自动适配纵轴", action: #selector(handleToggleAuto), keyEquivalent: "")
        autoItem.state = actions.isAutoScale ? .on : .off
        autoItem.target = self
        menu.addItem(autoItem)

        let resetItem = NSMenuItem(title: "重置图表视图 (⌥R)", action: #selector(handleResetView), keyEquivalent: "")
        resetItem.target = self
        menu.addItem(resetItem)

        menu.addItem(.separator())

        let clearItem = NSMenuItem(title: "清空本合约画线", action: #selector(handleClearDrawings), keyEquivalent: "")
        clearItem.target = self
        menu.addItem(clearItem)

        menu.addItem(.separator())

        let settingsItem = NSMenuItem(title: "设置…", action: #selector(handleOpenChartSettings), keyEquivalent: "")
        settingsItem.target = self
        menu.addItem(settingsItem)

        return menu
    }

    private func addLimitItems(to menu: NSMenu, actions: ChartContextMenuActions) {
        guard let choice = actions.chartLimit else { return }
        for side in ["long", "short"] where choice.side == nil || choice.side == side {
            let long = side == "long"
            let direction = choice.side == nil ? (long ? "做多" : "做空") : (long ? "加多" : "加空")
            let item = NSMenuItem(title: "限价\(direction)  \(choice.label)", action: #selector(handleLimit(_:)), keyEquivalent: "")
            item.image = NSImage(systemSymbolName: long ? "arrow.up.right" : "arrow.down.right", accessibilityDescription: nil)
            item.target = self
            item.representedObject = side
            menu.addItem(item)
        }
        menu.addItem(.separator())
    }

    private func addAlertItem(to menu: NSMenu, actions: ChartContextMenuActions) {
        let item = NSMenuItem(title: "在此价位添加价格报警 (\(PriceFormatter.format(actions.cursorPrice)))",
                              action: #selector(handleAddAlert), keyEquivalent: "")
        item.target = self
        menu.addItem(item)
    }

    @objc private func handleLimit(_ sender: NSMenuItem) {
        guard let side = sender.representedObject as? String else { return }
        activeMenuActions?.chartLimit?.select(side)
    }

    @objc private func handleOpenChartSettings() { activeMenuActions?.onOpenChartSettings() }

    @objc private func handleAddAlert() { activeMenuActions?.onAddAlertAtCursor() }
    @objc private func handleAddConditionAlert() { activeMenuActions?.onAddConditionAlert() }
    @objc private func handleDeleteHitAlert(_ sender: NSMenuItem) {
        if let id = sender.representedObject as? Int {
            activeMenuActions?.onDeleteHitAlert(id)
        }
    }
    @objc private func handleStructure() { activeMenuActions?.structureAction?.perform() }
    @objc private func handleAddHLine() { activeMenuActions?.onAddHLineAtCursor() }
    @objc private func handleCopyPrice() { activeMenuActions?.onCopyCursorPrice() }
    @objc private func handleToggleLog() { activeMenuActions?.onToggleLogScale() }
    @objc private func handleToggleAuto() { activeMenuActions?.onToggleAutoScale() }
    @objc private func handleResetView() { activeMenuActions?.onResetView() }
    @objc private func handleClearDrawings() { activeMenuActions?.onClearDrawings() }
    @objc private func handleDeleteHitDrawing(_ sender: NSMenuItem) {
        if let id = sender.representedObject as? String {
            activeMenuActions?.onDeleteHitDrawing(id)
        }
    }
    @objc private func handleToggleHitExtend(_ sender: NSMenuItem) {
        if let id = sender.representedObject as? String {
            activeMenuActions?.onToggleHitExtendRight(id)
        }
    }

    override func keyDown(with event: NSEvent) {
        if !handleChartKeyDown(event) {
            super.keyDown(with: event)
        }
    }

    @discardableResult
    private func handleChartKeyDown(_ event: NSEvent) -> Bool {
        // The chart may still be first responder after a popover closes.
        // Direct keyDown events must respect the same gate as the monitor.
        guard !isKeyboardCaptureSuspended else { return false }
        let centerX = bounds.width * 0.5
        let mods = event.modifierFlags.intersection(.deviceIndependentFlagsMask)

        // Option+Return -> TradingView quick flag toggle for active symbol
        if mods == .option && event.keyCode == 36 {
            callbacks?.onToggleFlag()
            return true
        }

        // Option shortcuts matching TradingView (⌥A, ⌥H, ⌥J, ⌥V, ⌥T, ⌥F, ⌥R, ⌥S)
        if mods == .option, let chars = event.charactersIgnoringModifiers?.lowercased() {
            switch chars {
            case "a":
                callbacks?.onQuickAlertAtCursor()
                return true
            case "h":
                callbacks?.onQuickHLineAtCursor()
                return true
            case "j":
                callbacks?.onShortcutTool(.hray)
                return true
            case "v":
                callbacks?.onShortcutTool(.vline)
                return true
            case "t":
                callbacks?.onShortcutTool(.trend)
                return true
            case "f":
                callbacks?.onShortcutTool(.fib)
                return true
            case "r":
                callbacks?.onResetToLatest()
                return true
            case "s":
                callbacks?.onQuickScreenshot()
                return true
            default:
                break
            }
        }

        // Ignore Command / Control combos so system menu shortcuts (⌘K, ⌘T, ⌘W, ⌘Z, ⌘D) pass through
        if mods.contains(.command) || mods.contains(.control) {
            return false
        }

        switch event.keyCode {
        case 123: // Left arrow -> pan older
            let step: CGFloat = mods.contains(.shift) ? 240 : 84
            callbacks?.onPan(step, 0)
            return true
        case 124: // Right arrow -> step forward in replay with Shift, else pan newer
            if isBarReplayActive && mods.contains(.shift) {
                callbacks?.onBarReplayStepForward()
                return true
            }
            let step: CGFloat = mods.contains(.shift) ? 240 : 84
            callbacks?.onPan(-step, 0)
            return true
        case 126: // Up arrow -> previous symbol in watchlist (or zoom in with Option)
            if mods.contains(.option) {
                callbacks?.onZoomTime(1.18, centerX)
            } else {
                callbacks?.onStepSymbol(-1)
            }
            return true
        case 125: // Down arrow -> next symbol in watchlist (or zoom out with Option)
            if mods.contains(.option) {
                callbacks?.onZoomTime(1.0 / 1.18, centerX)
            } else {
                callbacks?.onStepSymbol(1)
            }
            return true
        case 49: // Space -> Play/Pause when Bar Replay is active; otherwise step next symbol (TradingView browse)
            if isBarReplayActive {
                callbacks?.onBarReplayTogglePlay()
            } else {
                callbacks?.onStepSymbol(mods.contains(.shift) ? -1 : 1)
            }
            return true
        case 24: // '=' / '+' -> zoom in
            callbacks?.onZoomTime(1.18, centerX)
            return true
        case 27: // '-' -> zoom out
            callbacks?.onZoomTime(1.0 / 1.18, centerX)
            return true
        case 115, 119: // Home / End -> reset to latest
            callbacks?.onResetToLatest()
            return true
        case 51, 117: // Backspace / Delete
            callbacks?.onDeleteSelectedDrawing()
            return true
        case 53: // Escape
            callbacks?.onEscapeTool()
            return true
        default:
            // Direct typing matches TradingView muscle memory:
            // digits (0-9) open Quick Interval switcher; letters (A-Z) open Quick Symbol search.
            if mods.isEmpty || mods == .shift,
               let chars = event.charactersIgnoringModifiers,
               chars.count == 1,
               let scalar = chars.unicodeScalars.first {
                if CharacterSet.decimalDigits.contains(scalar) {
                    callbacks?.onQuickPeriodDigit(chars)
                    return true
                }
                if CharacterSet.letters.contains(scalar) {
                    callbacks?.onQuickSymbolType(chars.uppercased())
                    return true
                }
            }
            return false
        }
    }
}

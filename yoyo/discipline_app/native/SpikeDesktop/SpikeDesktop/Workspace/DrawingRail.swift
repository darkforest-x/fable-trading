import SwiftUI

/// 1:1 TradingView macOS Left Drawing Toolbar:
/// - Uniform 1.2px precision monochrome vector icons on a 22×22 optical grid
/// - Grouped tool families with hover right-edge flyout chevron & favorite star toggles
/// - Full TradingView toolset: Crosshair, Trend/Ray/HLine/HRay/VLine/Channel, Fib, Long/Short,
///   Rectangle, Text Annotation, Ruler, Box Zoom-In, Weak/Strong Magnet, Stay-in-Drawing,
///   Lock All Drawings, Hide Drawings/Indicators, Trash Menu, and Favorites Floating Bar toggle.
struct DrawingRail: View {
    var store: WorkspaceStore
    let palette: TerminalPalette

    @State private var hoveredKey: String?
    @State private var openPopoverKey: String?

    var body: some View {
        let tab = store.activeTab
        VStack(spacing: 4) {
            // 1. Cursor
            groupButton(.cursor, tab: tab)

            // 2. Trend Lines family (Trend / Ray / HLine / HRay / VLine / Channel)
            groupButton(.trendLines, tab: tab)

            // 3. Fibonacci family
            groupButton(.fib, tab: tab)

            // 4. Projection / Long & Short Position family
            groupButton(.projection, tab: tab)

            // 5. Geometric Shapes (Rectangle Zone)
            groupButton(.shapes, tab: tab)

            // 6. Text Annotation (T)
            groupButton(.annotation, tab: tab)

            railDivider

            // 7. Ruler (Measure)
            singleToolButton(.measure, tab: tab)

            // 8. Zoom-In Box Magnifier
            singleToolButton(.zoomIn, tab: tab)

            railDivider

            // 9. Magnet Mode (Weak / Strong / Off) — 1:1 TradingView solid white rounded square on dark chrome
            magnetButton

            // 10. Stay in Drawing Mode (Pencil + Padlock)
            actionButton(
                id: "stay",
                icon: .stayDrawing,
                active: store.stayInDrawingMode,
                tip: store.stayInDrawingMode ? "关闭保持绘图模式" : "保持绘图模式 (连续绘制)"
            ) {
                store.stayInDrawingMode.toggle()
            }

            // 11. Lock All Drawings (Open/Closed Padlock)
            actionButton(
                id: "lock",
                icon: .lock(locked: store.drawingsLocked),
                active: store.drawingsLocked,
                tip: store.drawingsLocked ? "解锁全部绘图" : "锁定所有绘图"
            ) {
                store.drawingsLocked.toggle()
                if store.drawingsLocked {
                    tab.controller.selectedDrawingId = nil
                }
            }

            // 12. Hide Drawings / Indicators (Eye + Brush)
            hideVisibilityButton(tab: tab)

            railDivider

            // 13. Remove Drawings / Indicators (Trash)
            trashButton(tab: tab)

            Spacer(minLength: 4)

            // 14. Favorites Floating Toolbar Toggle (Star)
            actionButton(
                id: "fav-star",
                icon: .star(filled: store.showFavoritesToolbar),
                active: store.showFavoritesToolbar,
                tip: store.showFavoritesToolbar ? "隐藏收藏绘图工具栏" : "显示收藏绘图工具栏"
            ) {
                withAnimation(.easeOut(duration: 0.16)) {
                    store.showFavoritesToolbar.toggle()
                }
            }
            .padding(.bottom, 8)
        }
        .padding(.top, 6)
        .frame(width: 52)
        .background(store.glassMode.isTranslucent ? Color.clear : palette.chromeBg)
    }

    // MARK: - Grouped Tool Button with Right-Edge Flyout Chevron

    private func groupButton(_ group: DrawingToolGroup, tab: ChartTabState) -> some View {
        let currentTool = store.activeTool(for: group)
        let active = (store.activeDrawingTool == currentTool) || group.tools.contains(store.activeDrawingTool)
        let displayTool = group.tools.contains(store.activeDrawingTool) ? store.activeDrawingTool : currentTool
        let key = "grp-\(group.rawValue)"
        let hovered = (hoveredKey == key)
        let hasSubmenu = group.tools.count > 1

        let fg: Color = active
            ? palette.controlActiveFg
            : (hovered ? palette.textPrimary : palette.textSecondary)
        let bg: Color = active
            ? palette.controlActiveBg
            : (hovered ? palette.rowHoverBg : Color.clear)

        return ZStack(alignment: .trailing) {
            Button {
                store.selectDrawingTool(displayTool)
            } label: {
                TVDrawingIcon(kind: iconKind(for: displayTool, group: group), color: fg)
                    .frame(width: 38, height: 38)
                    .background(bg)
                    .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .fastTooltip(
                displayTool.shortcutHint.map { "\(displayTool.title) (\($0))" } ?? displayTool.title,
                edge: .trailing,
                darkChrome: palette.darkChrome
            )

            if hasSubmenu {
                Button {
                    openPopoverKey = (openPopoverKey == key) ? nil : key
                } label: {
                    Image(systemName: "chevron.right")
                        .font(.system(size: 7.5, weight: .bold))
                        .foregroundStyle(hovered || openPopoverKey == key ? palette.textPrimary : palette.textMuted.opacity(0.65))
                        .frame(width: 10, height: 26)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .offset(x: 4)
                .opacity(hovered || openPopoverKey == key ? 1 : 0.01)
                .popover(
                    isPresented: Binding(
                        get: { openPopoverKey == key },
                        set: { if !$0 && openPopoverKey == key { openPopoverKey = nil } }
                    ),
                    arrowEdge: .trailing
                ) {
                    toolGroupFlyout(group)
                }
            }
        }
        .frame(width: 48, height: 38)
        .onHover { inside in
            hoveredKey = inside ? key : (hoveredKey == key ? nil : hoveredKey)
        }
        .contextMenu {
            if hasSubmenu {
                ForEach(group.tools) { t in
                    Button {
                        store.selectDrawingTool(t)
                    } label: {
                        HStack {
                            Text(t.title)
                            if store.activeDrawingTool == t { Image(systemName: "checkmark") }
                        }
                    }
                }
            }
        }
    }

    private func toolGroupFlyout(_ group: DrawingToolGroup) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(group.title)
                .font(.system(size: 10.5, weight: .semibold))
                .foregroundStyle(palette.textMuted)
                .padding(.horizontal, 10)
                .padding(.top, 6)
                .padding(.bottom, 4)

            ForEach(group.tools) { tool in
                let sel = (store.activeDrawingTool == tool)
                let fav = store.favoriteDrawingTools.contains(tool)
                HStack(spacing: 8) {
                    Button {
                        store.selectDrawingTool(tool)
                        openPopoverKey = nil
                    } label: {
                        HStack(spacing: 8) {
                            TVDrawingIcon(kind: iconKind(for: tool, group: nil), color: sel ? palette.controlActiveFg : palette.textSecondary, iconSize: 20)
                                .frame(width: 20, height: 20)
                            Text(tool.title)
                                .font(.system(size: 12, weight: sel ? .semibold : .regular))
                                .foregroundStyle(palette.textPrimary)
                            Spacer(minLength: 10)
                            if let sc = tool.shortcutHint {
                                Text(sc)
                                    .font(.system(size: 10, design: .monospaced))
                                    .foregroundStyle(palette.textMuted)
                            }
                        }
                        .padding(.vertical, 5)
                        .padding(.leading, 8)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)

                    Button {
                        store.toggleFavoriteTool(tool)
                    } label: {
                        Image(systemName: fav ? "star.fill" : "star")
                            .font(.system(size: 10.5))
                            .foregroundStyle(fav ? palette.warn : palette.textMuted.opacity(0.6))
                            .frame(width: 24, height: 24)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .padding(.trailing, 4)
                }
                .background(sel ? palette.controlActiveBg : Color.clear)
                .clipShape(RoundedRectangle(cornerRadius: 5))
            }
        }
        .padding(6)
        .frame(width: 214)
        .background(palette.chromeBg)
        .preferredColorScheme(palette.darkChrome ? .dark : .light)
    }

    // MARK: - Single Tool / Utility Controls

    private func singleToolButton(_ tool: DrawingToolType, tab: ChartTabState) -> some View {
        let active = (store.activeDrawingTool == tool)
        let key = "single-\(tool.rawValue)"
        let hovered = (hoveredKey == key)
        return Button {
            if active {
                store.selectDrawingTool(.select)
            } else {
                store.selectDrawingTool(tool)
            }
        } label: {
            TVDrawingIcon(
                kind: iconKind(for: tool, group: nil),
                color: active ? palette.controlActiveFg : (hovered ? palette.textPrimary : palette.textSecondary)
            )
            .frame(width: 38, height: 38)
            .background(active ? palette.controlActiveBg : (hovered ? palette.rowHoverBg : Color.clear))
            .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
            .contentShape(Rectangle())
        }
        .onHover { hoveredKey = $0 ? key : (hoveredKey == key ? nil : hoveredKey) }
        .buttonStyle(.plain)
        .fastTooltip(
            tool.shortcutHint.map { "\(tool.title) (\($0))" } ?? tool.title,
            edge: .trailing,
            darkChrome: palette.darkChrome
        )
    }

    private var magnetButton: some View {
        let key = "magnet"
        let active = store.magnetMode.isEnabled
        let hovered = (hoveredKey == key)
        let solid = active && palette.darkChrome
        let fg: Color = solid
            ? palette.solidActiveFg
            : (active ? palette.controlActiveFg : (hovered ? palette.textPrimary : palette.textSecondary))
        let bg: Color = solid
            ? palette.solidActiveBg
            : (active ? palette.controlActiveBg : (hovered ? palette.rowHoverBg : Color.clear))

        return ZStack(alignment: .trailing) {
            Button {
                store.magnetMode = active ? .off : .weak
            } label: {
                TVDrawingIcon(kind: .magnet(strong: store.magnetMode == .strong), color: fg)
                    .frame(width: 38, height: 38)
                    .background(bg)
                    .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .fastTooltip("\(store.magnetMode.title) (点击开关 · 右侧箭头选强/弱)", edge: .trailing, darkChrome: palette.darkChrome)

            Button {
                openPopoverKey = (openPopoverKey == key) ? nil : key
            } label: {
                Image(systemName: "chevron.right")
                    .font(.system(size: 7.5, weight: .bold))
                    .foregroundStyle(hovered || openPopoverKey == key ? palette.textPrimary : palette.textMuted.opacity(0.65))
                    .frame(width: 10, height: 26)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .offset(x: 4)
            .opacity(hovered || openPopoverKey == key ? 1 : 0.01)
            .popover(
                isPresented: Binding(
                    get: { openPopoverKey == key },
                    set: { if !$0 && openPopoverKey == key { openPopoverKey = nil } }
                ),
                arrowEdge: .trailing
            ) {
                VStack(alignment: .leading, spacing: 2) {
                    ForEach([MagnetMode.weak, .strong, .off]) { mode in
                        Button {
                            store.magnetMode = mode
                            openPopoverKey = nil
                        } label: {
                            HStack(spacing: 8) {
                                TVDrawingIcon(kind: .magnet(strong: mode == .strong), color: store.magnetMode == mode ? palette.textPrimary : palette.textSecondary, iconSize: 18)
                                    .frame(width: 18, height: 18)
                                Text(mode.title)
                                    .font(.system(size: 12, weight: store.magnetMode == mode ? .semibold : .regular))
                                    .foregroundStyle(palette.textPrimary)
                                Spacer()
                                if store.magnetMode == mode {
                                    Image(systemName: "checkmark")
                                        .font(.system(size: 10, weight: .bold))
                                        .foregroundStyle(palette.textPrimary)
                                }
                            }
                            .padding(.horizontal, 8)
                            .padding(.vertical, 6)
                            .background(store.magnetMode == mode ? palette.controlActiveBg : Color.clear)
                            .clipShape(RoundedRectangle(cornerRadius: 5))
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                    }
                }
                .padding(6)
                .frame(width: 168)
                .background(palette.chromeBg)
                .preferredColorScheme(palette.darkChrome ? .dark : .light)
            }
        }
        .frame(width: 48, height: 38)
        .onHover { hoveredKey = $0 ? key : (hoveredKey == key ? nil : hoveredKey) }
    }

    private func hideVisibilityButton(tab: ChartTabState) -> some View {
        let key = "hide"
        let hidden = !tab.overlayConfig.showDrawings
        let hovered = (hoveredKey == key)
        return ZStack(alignment: .trailing) {
            Button {
                tab.overlayConfig.showDrawings.toggle()
            } label: {
                TVDrawingIcon(
                    kind: .eyeBrush(hidden: hidden),
                    color: hidden ? palette.controlActiveFg : (hovered ? palette.textPrimary : palette.textSecondary)
                )
                .frame(width: 38, height: 38)
                .background(hidden ? palette.controlActiveBg : (hovered ? palette.rowHoverBg : Color.clear))
                .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .fastTooltip(hidden ? "显示所有绘图" : "隐藏所有绘图 (右侧箭头更多)", edge: .trailing, darkChrome: palette.darkChrome)

            Button {
                openPopoverKey = (openPopoverKey == key) ? nil : key
            } label: {
                Image(systemName: "chevron.right")
                    .font(.system(size: 7.5, weight: .bold))
                    .foregroundStyle(hovered || openPopoverKey == key ? palette.textPrimary : palette.textMuted.opacity(0.65))
                    .frame(width: 10, height: 26)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .offset(x: 4)
            .opacity(hovered || openPopoverKey == key ? 1 : 0.01)
            .popover(
                isPresented: Binding(
                    get: { openPopoverKey == key },
                    set: { if !$0 && openPopoverKey == key { openPopoverKey = nil } }
                ),
                arrowEdge: .trailing
            ) {
                VStack(alignment: .leading, spacing: 2) {
                    flyoutMenuRow(tab.overlayConfig.showDrawings ? "隐藏绘图" : "显示绘图") {
                        tab.overlayConfig.showDrawings.toggle()
                        openPopoverKey = nil
                    }
                    flyoutMenuRow(tab.overlayConfig.showCloud ? "隐藏指标 (纯净裸 K)" : "恢复主图指标") {
                        let next = !tab.overlayConfig.showCloud
                        tab.overlayConfig.showCloud = next
                        tab.overlayConfig.showMonthFib = next
                        tab.overlayConfig.showMondayFib = next
                        tab.overlayConfig.showTrendline = next
                        tab.recomputeIndicators()
                        openPopoverKey = nil
                    }
                }
                .padding(6)
                .frame(width: 174)
                .background(palette.chromeBg)
                .preferredColorScheme(palette.darkChrome ? .dark : .light)
            }
        }
        .frame(width: 48, height: 38)
        .onHover { hoveredKey = $0 ? key : (hoveredKey == key ? nil : hoveredKey) }
    }

    private func trashButton(tab: ChartTabState) -> some View {
        let key = "trash"
        let hovered = (hoveredKey == key)
        let disabled = tab.drawings.isEmpty
        return ZStack(alignment: .trailing) {
            Button {
                tab.clearDrawings()
                store.showToast("已移除当前合约全部绘图")
            } label: {
                TVDrawingIcon(
                    kind: .trash,
                    color: disabled ? palette.textMuted.opacity(0.4) : (hovered ? palette.bear : palette.textSecondary)
                )
                .frame(width: 38, height: 38)
                .background(hovered && !disabled ? palette.rowHoverBg : Color.clear)
                .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .disabled(disabled)
            .fastTooltip("移除本合约全部绘图 (⌘Z 撤销上一条)", edge: .trailing, darkChrome: palette.darkChrome)

            Button {
                openPopoverKey = (openPopoverKey == key) ? nil : key
            } label: {
                Image(systemName: "chevron.right")
                    .font(.system(size: 7.5, weight: .bold))
                    .foregroundStyle(hovered || openPopoverKey == key ? palette.textPrimary : palette.textMuted.opacity(0.65))
                    .frame(width: 10, height: 26)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .offset(x: 4)
            .opacity(hovered || openPopoverKey == key ? 1 : 0.01)
            .popover(
                isPresented: Binding(
                    get: { openPopoverKey == key },
                    set: { if !$0 && openPopoverKey == key { openPopoverKey = nil } }
                ),
                arrowEdge: .trailing
            ) {
                VStack(alignment: .leading, spacing: 2) {
                    flyoutMenuRow("撤销上一条绘图 (⌘Z)", disabled: tab.drawings.isEmpty) {
                        tab.undoLastDrawing()
                        openPopoverKey = nil
                    }
                    flyoutMenuRow("移除 \(tab.drawings.count) 个绘图", destructive: true, disabled: tab.drawings.isEmpty) {
                        tab.clearDrawings()
                        openPopoverKey = nil
                    }
                }
                .padding(6)
                .frame(width: 190)
                .background(palette.chromeBg)
                .preferredColorScheme(palette.darkChrome ? .dark : .light)
            }
        }
        .frame(width: 48, height: 38)
        .onHover { hoveredKey = $0 ? key : (hoveredKey == key ? nil : hoveredKey) }
    }

    private func flyoutMenuRow(_ title: String, destructive: Bool = false, disabled: Bool = false, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack {
                Text(title)
                    .font(.system(size: 12))
                    .foregroundStyle(disabled ? palette.textMuted.opacity(0.45) : (destructive ? palette.bear : palette.textPrimary))
                Spacer()
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 6)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(disabled)
    }

    private func actionButton(
        id: String,
        icon: TVDrawingIcon.Kind,
        active: Bool,
        tip: String,
        action: @escaping () -> Void
    ) -> some View {
        let hovered = (hoveredKey == id)
        return Button(action: action) {
            TVDrawingIcon(
                kind: icon,
                color: active ? palette.controlActiveFg : (hovered ? palette.textPrimary : palette.textSecondary)
            )
            .frame(width: 38, height: 38)
            .background(active ? palette.controlActiveBg : (hovered ? palette.rowHoverBg : Color.clear))
            .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
            .contentShape(Rectangle())
        }
        .onHover { hoveredKey = $0 ? id : (hoveredKey == id ? nil : hoveredKey) }
        .buttonStyle(.plain)
        .fastTooltip(tip, edge: .trailing, darkChrome: palette.darkChrome)
    }

    private var railDivider: some View {
        Rectangle()
            .fill(palette.hairline)
            .frame(width: 24, height: 1)
            .padding(.vertical, 4)
    }

    private func iconKind(for tool: DrawingToolType, group: DrawingToolGroup?) -> TVDrawingIcon.Kind {
        if let g = group, g == .projection && store.activeDrawingTool != .short {
            return .projectionGroup
        }
        switch tool {
        case .select: return .crosshair
        case .trend: return .trend
        case .ray: return .ray
        case .hline: return .hline
        case .hray: return .hray
        case .vline: return .vline
        case .channel: return .channel
        case .fib: return .fib
        case .long: return .longPos
        case .short: return .shortPos
        case .rect: return .brushRect
        case .text: return .textT
        case .measure: return .ruler
        case .zoomIn: return .zoomIn
        }
    }
}

// MARK: - 1:1 TradingView Floating Favorites Drawing Bar

struct FavoriteDrawingToolbar: View {
    var store: WorkspaceStore
    let palette: TerminalPalette

    @Environment(\.appDensity) private var appDensity
    @State private var hoveredId: String?

    var body: some View {
        let metrics = FavoriteDrawingToolbarMetrics(density: appDensity)

        HStack(spacing: 4) {
            Image(systemName: "line.3.horizontal")
                .font(.system(size: metrics.handleIconSize))
                .foregroundStyle(palette.textMuted)
                .frame(width: metrics.handleWidth, height: metrics.controlHeight)
                .contentShape(Rectangle())

            ViewThatFits(in: .horizontal) {
                toolButtons(metrics)
                ScrollView(.horizontal) {
                    toolButtons(metrics)
                }
                .scrollIndicators(.hidden)
                .frame(height: metrics.controlHeight)
            }

            Button {
                withAnimation(.easeOut(duration: 0.14)) {
                    store.showFavoritesToolbar = false
                }
            } label: {
                Image(systemName: "xmark")
                    .font(.system(size: metrics.closeIconSize, weight: .semibold))
                    .foregroundStyle(palette.textMuted)
                    .frame(width: metrics.closeWidth, height: metrics.controlHeight)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
        }
        .padding(.horizontal, metrics.horizontalPadding)
        .padding(.vertical, metrics.verticalPadding)
        .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: 7, isModal: true)
        .shadow(color: Color.black.opacity(0.26), radius: 10, y: 4)
    }

    private func toolButtons(_ metrics: FavoriteDrawingToolbarMetrics) -> some View {
        HStack(spacing: 4) {
            ForEach(store.favoriteDrawingTools) { tool in
                let active = (store.activeDrawingTool == tool)
                let hovered = (hoveredId == tool.id)
                Button {
                    store.selectDrawingTool(tool)
                } label: {
                    TVDrawingIcon(
                        kind: iconFor(tool),
                        color: active ? palette.controlActiveFg : (hovered ? palette.textPrimary : palette.textSecondary),
                        iconSize: metrics.iconSize
                    )
                    .frame(width: metrics.controlWidth, height: metrics.controlHeight)
                    .background(active ? palette.controlActiveBg : (hovered ? palette.rowHoverBg : Color.clear))
                    .clipShape(RoundedRectangle(cornerRadius: 5))
                    .contentShape(Rectangle())
                }
                .onHover { hoveredId = $0 ? tool.id : (hoveredId == tool.id ? nil : hoveredId) }
                .buttonStyle(.plain)
                .fastTooltip(tool.title, edge: .bottom, darkChrome: palette.darkChrome)
            }
        }
        .fixedSize()
    }

    private func iconFor(_ tool: DrawingToolType) -> TVDrawingIcon.Kind {
        switch tool {
        case .select: return .crosshair
        case .trend: return .trend
        case .ray: return .ray
        case .hline: return .hline
        case .hray: return .hray
        case .vline: return .vline
        case .channel: return .channel
        case .fib: return .fib
        case .long: return .longPos
        case .short: return .shortPos
        case .rect: return .brushRect
        case .text: return .textT
        case .measure: return .ruler
        case .zoomIn: return .zoomIn
        }
    }
}

private struct FavoriteDrawingToolbarMetrics {
    let iconSize: CGFloat
    let controlWidth: CGFloat
    let controlHeight: CGFloat
    let handleWidth: CGFloat
    let handleIconSize: CGFloat
    let closeWidth: CGFloat
    let closeIconSize: CGFloat
    let horizontalPadding: CGFloat
    let verticalPadding: CGFloat

    init(density: AppDensity) {
        switch density {
        case .compact:
            iconSize = 22
            controlWidth = 32
            controlHeight = 30
            handleWidth = 22
            handleIconSize = 11
            closeWidth = 24
            closeIconSize = 12
            horizontalPadding = 6
            verticalPadding = 4
        case .standard:
            iconSize = 26
            controlWidth = 36
            controlHeight = 36
            handleWidth = 24
            handleIconSize = 12
            closeWidth = 28
            closeIconSize = 13
            horizontalPadding = 7
            verticalPadding = 4
        case .comfortable:
            iconSize = 29
            controlWidth = 40
            controlHeight = 40
            handleWidth = 26
            handleIconSize = 13
            closeWidth = 30
            closeIconSize = 14
            horizontalPadding = 8
            verticalPadding = 4
        }
    }
}

// MARK: - Inline Text Annotation Modal

struct TextAnnotationModal: View {
    var store: WorkspaceStore
    let draft: TextAnnotationDraft
    let palette: TerminalPalette

    @State private var text: String = ""
    @FocusState private var focused: Bool

    var body: some View {
        ZStack {
            Color.black.opacity(palette.darkChrome ? 0.48 : 0.22)
                .ignoresSafeArea()
                .onTapGesture { dismiss() }

            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Text(draft.editingDrawingId == nil ? "添加图表文字标注" : "编辑文字标注")
                        .font(.system(size: 13.5, weight: .semibold))
                        .foregroundStyle(palette.textPrimary)
                    Spacer()
                    Button { dismiss() } label: {
                        Image(systemName: "xmark")
                            .font(.system(size: 11, weight: .semibold))
                            .foregroundStyle(palette.textSecondary)
                    }
                    .buttonStyle(.plain)
                }

                TextField("输入标注内容，例如：前高阻力 / 流动性扫损…", text: $text)
                    .textFieldStyle(.plain)
                    .font(.system(size: 13))
                    .foregroundStyle(palette.textPrimary)
                    .focused($focused)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 8)
                    .background(palette.rowHoverBg)
                    .overlay(RoundedRectangle(cornerRadius: 6).stroke(palette.hairline, lineWidth: 1))
                    .clipShape(RoundedRectangle(cornerRadius: 6))
                    .onSubmit { commit() }

                HStack {
                    Spacer()
                    Button("取消") { dismiss() }
                        .buttonStyle(.plain)
                        .font(.system(size: 12))
                        .foregroundStyle(palette.textSecondary)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                    Button("确定") { commit() }
                        .buttonStyle(.plain)
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(palette.solidActiveFg)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 5)
                        .background(palette.solidActiveBg)
                        .clipShape(RoundedRectangle(cornerRadius: 6))
                }
            }
            .padding(16)
            .frame(width: 310)
            .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: 10, isModal: true)
            .shadow(color: Color.black.opacity(0.4), radius: 22, y: 10)
        }
        .onAppear {
            text = draft.text
            focused = true
        }
        .onExitCommand { dismiss() }
    }

    private func commit() {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { dismiss(); return }
        let tab = store.activeTab
        if let editId = draft.editingDrawingId,
           var existing = tab.drawings.first(where: { $0.id == editId }) {
            existing.text = trimmed
            tab.updateDrawing(existing, persist: true)
        } else {
            let item = ChartDrawingItem(
                id: UUID().uuidString,
                type: .text,
                points: [draft.point],
                colorHex: 0x2962FF,
                text: trimmed
            )
            tab.addDrawing(item)
            if !store.stayInDrawingMode {
                store.activeDrawingTool = .select
            }
        }
        dismiss()
    }

    private func dismiss() {
        store.textAnnotationDraft = nil
    }
}

// MARK: - 1:1 TradingView Precision Vector Icon Library (Uniform 1.2px Stroke on 22×22 Grid)

struct TVDrawingIcon: View {
    enum Kind {
        case crosshair
        case trend
        case ray
        case hline
        case hray
        case vline
        case channel
        case fib
        case projectionGroup
        case longPos
        case shortPos
        case brushRect
        case textT
        case ruler
        case zoomIn
        case magnet(strong: Bool)
        case stayDrawing
        case lock(locked: Bool)
        case eyeBrush(hidden: Bool)
        case trash
        case star(filled: Bool)
    }

    let kind: Kind
    let color: Color
    var iconSize: CGFloat = 26

    var body: some View {
        Canvas { ctx, size in
            // Normalize onto a 22×22 optical grid centered inside `size`
            let s = min(size.width, size.height)
            let ox = (size.width - s) * 0.5
            let oy = (size.height - s) * 0.5
            func pt(_ x: CGFloat, _ y: CGFloat) -> CGPoint {
                CGPoint(x: ox + x / 22.0 * s, y: oy + y / 22.0 * s)
            }
            let st = StrokeStyle(lineWidth: s >= 24 ? 1.35 : 1.15, lineCap: .round, lineJoin: .round)

            func circleNode(_ x: CGFloat, _ y: CGFloat, r: CGFloat = 1.9) {
                let c = pt(x, y)
                let rr = r / 22.0 * s
                let rect = CGRect(x: c.x - rr, y: c.y - rr, width: rr * 2, height: rr * 2)
                ctx.stroke(Path(ellipseIn: rect), with: .color(color), style: st)
            }

            switch kind {
            case .crosshair:
                var p = Path()
                p.move(to: pt(11, 3.2)); p.addLine(to: pt(11, 8.6))
                p.move(to: pt(11, 13.4)); p.addLine(to: pt(11, 18.8))
                p.move(to: pt(3.2, 11)); p.addLine(to: pt(8.6, 11))
                p.move(to: pt(13.4, 11)); p.addLine(to: pt(18.8, 11))
                ctx.stroke(p, with: .color(color), style: st)

            case .trend:
                var p = Path()
                p.move(to: pt(6.4, 15.6)); p.addLine(to: pt(15.6, 6.4))
                ctx.stroke(p, with: .color(color), style: st)
                circleNode(5.0, 17.0)
                circleNode(17.0, 5.0)

            case .ray:
                var p = Path()
                p.move(to: pt(6.2, 15.8)); p.addLine(to: pt(18.5, 3.5))
                p.move(to: pt(14.5, 3.5)); p.addLine(to: pt(18.5, 3.5)); p.addLine(to: pt(18.5, 7.5))
                ctx.stroke(p, with: .color(color), style: st)
                circleNode(4.8, 17.2)

            case .hline:
                var p = Path()
                p.move(to: pt(3.0, 11)); p.addLine(to: pt(9.0, 11))
                p.move(to: pt(13.0, 11)); p.addLine(to: pt(19.0, 11))
                ctx.stroke(p, with: .color(color), style: st)
                circleNode(11.0, 11.0)

            case .hray:
                var p = Path()
                p.move(to: pt(7.2, 11)); p.addLine(to: pt(18.8, 11))
                ctx.stroke(p, with: .color(color), style: st)
                circleNode(5.2, 11.0)

            case .vline:
                var p = Path()
                p.move(to: pt(11, 3.0)); p.addLine(to: pt(11, 9.0))
                p.move(to: pt(11, 13.0)); p.addLine(to: pt(11, 19.0))
                ctx.stroke(p, with: .color(color), style: st)
                circleNode(11.0, 11.0)

            case .channel:
                var p = Path()
                p.move(to: pt(4.5, 13.5)); p.addLine(to: pt(15.5, 5.5))
                p.move(to: pt(6.5, 17.0)); p.addLine(to: pt(17.5, 9.0))
                ctx.stroke(p, with: .color(color), style: st)
                circleNode(10.0, 9.5, r: 1.6)
                circleNode(12.0, 13.0, r: 1.6)

            case .fib:
                // 1:1 TradingView Fib icon: 4 crisp horizontal lines with 2 hollow anchor nodes
                var p = Path()
                p.move(to: pt(3.5, 5.0)); p.addLine(to: pt(18.5, 5.0))
                p.move(to: pt(3.5, 9.0)); p.addLine(to: pt(14.0, 9.0))
                p.move(to: pt(17.8, 9.0)); p.addLine(to: pt(18.5, 9.0))
                p.move(to: pt(3.5, 13.0)); p.addLine(to: pt(18.5, 13.0))
                p.move(to: pt(3.5, 17.0)); p.addLine(to: pt(4.2, 17.0))
                p.move(to: pt(8.0, 17.0)); p.addLine(to: pt(18.5, 17.0))
                ctx.stroke(p, with: .color(color), style: st)
                circleNode(15.9, 9.0, r: 1.7)
                circleNode(6.1, 17.0, r: 1.7)

            case .projectionGroup:
                // 1:1 TradingView Long/Short tool group icon: two horizontal bars + left hollow circles + middle 'L'
                var p = Path()
                p.move(to: pt(7.2, 6.0)); p.addLine(to: pt(18.5, 6.0))
                p.move(to: pt(7.2, 16.0)); p.addLine(to: pt(18.5, 16.0))
                p.move(to: pt(4.2, 11.8)); p.addLine(to: pt(18.5, 11.8))
                // Small 'L' inside upper zone
                p.move(to: pt(10.2, 8.2)); p.addLine(to: pt(10.2, 11.0)); p.addLine(to: pt(12.8, 11.0))
                ctx.stroke(p, with: .color(color), style: st)
                circleNode(5.2, 6.0, r: 1.7)
                circleNode(5.2, 16.0, r: 1.7)

            case .longPos:
                var p = Path()
                p.move(to: pt(3.5, 13.2)); p.addLine(to: pt(18.5, 13.2))
                p.addRect(CGRect(origin: pt(5.0, 5.2), size: CGSize(width: 12.0 / 22.0 * s, height: 8.0 / 22.0 * s)))
                p.addRect(CGRect(origin: pt(5.0, 13.2), size: CGSize(width: 12.0 / 22.0 * s, height: 3.8 / 22.0 * s)))
                ctx.stroke(p, with: .color(color), style: st)

            case .shortPos:
                var p = Path()
                p.move(to: pt(3.5, 8.8)); p.addLine(to: pt(18.5, 8.8))
                p.addRect(CGRect(origin: pt(5.0, 5.0), size: CGSize(width: 12.0 / 22.0 * s, height: 3.8 / 22.0 * s)))
                p.addRect(CGRect(origin: pt(5.0, 8.8), size: CGSize(width: 12.0 / 22.0 * s, height: 8.2 / 22.0 * s)))
                ctx.stroke(p, with: .color(color), style: st)

            case .brushRect:
                // 1:1 TradingView elegant brush + geometric box feel
                var p = Path()
                let r = CGRect(origin: pt(4.6, 5.6), size: CGSize(width: 12.8 / 22.0 * s, height: 10.8 / 22.0 * s))
                p.addRoundedRect(in: r, cornerSize: CGSize(width: 1.5, height: 1.5))
                ctx.stroke(p, with: .color(color), style: st)
                circleNode(4.6, 5.6, r: 1.5)
                circleNode(17.4, 16.4, r: 1.5)

            case .textT:
                // 1:1 TradingView serif capital T
                var p = Path()
                p.move(to: pt(5.5, 7.2)); p.addLine(to: pt(5.5, 5.2)); p.addLine(to: pt(16.5, 5.2)); p.addLine(to: pt(16.5, 7.2))
                p.move(to: pt(11.0, 5.2)); p.addLine(to: pt(11.0, 17.2))
                p.move(to: pt(8.5, 17.2)); p.addLine(to: pt(13.5, 17.2))
                ctx.stroke(p, with: .color(color), style: st)

            case .ruler:
                // 1:1 TradingView 45-degree diagonal ruler with fine tick marks
                ctx.drawLayer { layer in
                    layer.translateBy(x: ox + s * 0.5, y: oy + s * 0.5)
                    layer.rotate(by: .degrees(-45))
                    let rw = 16.0 / 22.0 * s
                    let rh = 5.4 / 22.0 * s
                    var p = Path()
                    p.addRoundedRect(in: CGRect(x: -rw * 0.5, y: -rh * 0.5, width: rw, height: rh), cornerSize: CGSize(width: 1.2, height: 1.2))
                    for k in -2...2 {
                        let x = CGFloat(k) * (rw / 6.0)
                        let th = (k % 2 == 0) ? rh * 0.48 : rh * 0.32
                        p.move(to: CGPoint(x: x, y: -rh * 0.5))
                        p.addLine(to: CGPoint(x: x, y: -rh * 0.5 + th))
                    }
                    layer.stroke(p, with: .color(color), style: st)
                }

            case .zoomIn:
                // 1:1 TradingView circular magnifier with '+' inside + 45° handle
                let center = pt(9.8, 9.8)
                let rad = 5.6 / 22.0 * s
                var p = Path()
                p.addEllipse(in: CGRect(x: center.x - rad, y: center.y - rad, width: rad * 2, height: rad * 2))
                p.move(to: pt(13.9, 13.9)); p.addLine(to: pt(18.2, 18.2))
                p.move(to: pt(9.8, 7.2)); p.addLine(to: pt(9.8, 12.4))
                p.move(to: pt(7.2, 9.8)); p.addLine(to: pt(12.4, 9.8))
                ctx.stroke(p, with: .color(color), style: st)

            case .magnet(let strong):
                // 1:1 TradingView inverted-U hollow horseshoe magnet with two flat pole tips at bottom!
                var p = Path()
                // Outer arch + legs
                p.move(to: pt(5.4, 17.5))
                p.addLine(to: pt(5.4, 9.8))
                p.addCurve(to: pt(16.6, 9.8), control1: pt(5.4, 3.0), control2: pt(16.6, 3.0))
                p.addLine(to: pt(16.6, 17.5))
                p.addLine(to: pt(13.4, 17.5))
                p.addLine(to: pt(13.4, 9.8))
                p.addCurve(to: pt(8.6, 9.8), control1: pt(13.4, 6.4), control2: pt(8.6, 6.4))
                p.addLine(to: pt(8.6, 17.5))
                p.closeSubpath()
                // Horizontal pole bands near bottom
                p.move(to: pt(5.4, 14.3)); p.addLine(to: pt(8.6, 14.3))
                p.move(to: pt(13.4, 14.3)); p.addLine(to: pt(16.6, 14.3))
                ctx.stroke(p, with: .color(color), style: st)
                if strong {
                    // Subtle lightning spark at top for Strong Magnet
                    var spark = Path()
                    spark.move(to: pt(11.4, 1.5)); spark.addLine(to: pt(10.0, 3.5)); spark.addLine(to: pt(11.6, 3.5)); spark.addLine(to: pt(10.4, 5.2))
                    ctx.stroke(spark, with: .color(color), style: StrokeStyle(lineWidth: 1.0, lineCap: .round, lineJoin: .round))
                }

            case .stayDrawing:
                // 1:1 TradingView diagonal pencil + small padlock in lower-right
                var p = Path()
                p.move(to: pt(4.2, 13.8)); p.addLine(to: pt(11.6, 6.4)); p.addLine(to: pt(14.0, 8.8)); p.addLine(to: pt(6.6, 16.2)); p.addLine(to: pt(3.8, 16.6)); p.closeSubpath()
                p.move(to: pt(9.8, 8.2)); p.addLine(to: pt(12.2, 10.6))
                // Mini lock bottom-right
                p.addRoundedRect(in: CGRect(origin: pt(12.6, 14.0), size: CGSize(width: 5.4 / 22.0 * s, height: 4.4 / 22.0 * s)), cornerSize: CGSize(width: 1, height: 1))
                p.move(to: pt(13.9, 14.0)); p.addLine(to: pt(13.9, 12.6))
                p.addCurve(to: pt(16.7, 12.6), control1: pt(13.9, 11.0), control2: pt(16.7, 11.0))
                p.addLine(to: pt(16.7, 14.0))
                ctx.stroke(p, with: .color(color), style: st)

            case .lock(let locked):
                // 1:1 TradingView open / closed padlock
                var p = Path()
                let body = CGRect(origin: pt(5.6, 10.2), size: CGSize(width: 10.8 / 22.0 * s, height: 8.0 / 22.0 * s))
                p.addRoundedRect(in: body, cornerSize: CGSize(width: 2.0, height: 2.0))
                if locked {
                    p.move(to: pt(7.8, 10.2)); p.addLine(to: pt(7.8, 7.6))
                    p.addCurve(to: pt(14.2, 7.6), control1: pt(7.8, 3.8), control2: pt(14.2, 3.8))
                    p.addLine(to: pt(14.2, 10.2))
                } else {
                    p.move(to: pt(7.8, 10.2)); p.addLine(to: pt(7.8, 7.2))
                    p.addCurve(to: pt(14.0, 5.4), control1: pt(7.8, 3.6), control2: pt(13.2, 3.4))
                }
                p.move(to: pt(11.0, 13.0)); p.addLine(to: pt(11.0, 15.2))
                ctx.stroke(p, with: .color(color), style: st)

            case .eyeBrush(let hidden):
                // 1:1 TradingView sleek almond eye + delicate lower-right mini brush (matches user reference screenshot)
                var p = Path()
                p.move(to: pt(2.6, 9.6))
                p.addCurve(to: pt(17.4, 9.6), control1: pt(6.2, 4.4), control2: pt(13.8, 4.4))
                p.addCurve(to: pt(2.6, 9.6), control1: pt(13.8, 14.8), control2: pt(6.2, 14.8))
                ctx.stroke(p, with: .color(color), style: st)
                circleNode(10.0, 9.6, r: 2.35)
                if hidden {
                    var sl = Path()
                    sl.move(to: pt(4.2, 15.6)); sl.addLine(to: pt(15.8, 3.6))
                    ctx.stroke(sl, with: .color(color), style: st)
                } else {
                    // Delicate lower-right brush glyph matching TradingView Hide Drawings icon
                    var br = Path()
                    br.move(to: pt(13.0, 18.8))
                    br.addQuadCurve(to: pt(16.0, 16.2), control: pt(13.8, 16.0))
                    br.addLine(to: pt(19.0, 13.8))
                    br.move(to: pt(13.0, 18.8))
                    br.addQuadCurve(to: pt(16.9, 17.7), control: pt(15.6, 19.2))
                    ctx.stroke(br, with: .color(color), style: StrokeStyle(lineWidth: 1.15, lineCap: .round, lineJoin: .round))
                }

            case .trash:
                // 1:1 TradingView crisp trapezoid trash can with dual vertical ribs
                var p = Path()
                p.move(to: pt(4.6, 6.8)); p.addLine(to: pt(17.4, 6.8))
                p.move(to: pt(8.5, 6.8)); p.addLine(to: pt(8.5, 4.8)); p.addLine(to: pt(13.5, 4.8)); p.addLine(to: pt(13.5, 6.8))
                p.move(to: pt(6.2, 6.8)); p.addLine(to: pt(7.2, 17.8)); p.addLine(to: pt(14.8, 17.8)); p.addLine(to: pt(15.8, 6.8))
                p.move(to: pt(9.6, 9.8)); p.addLine(to: pt(9.8, 15.0))
                p.move(to: pt(12.4, 9.8)); p.addLine(to: pt(12.2, 15.0))
                ctx.stroke(p, with: .color(color), style: st)

            case .star(let filled):
                var p = Path()
                let cx: CGFloat = 11.0, cy: CGFloat = 11.3
                let rOut: CGFloat = 7.2, rIn: CGFloat = 3.1
                for i in 0..<10 {
                    let angle = (CGFloat(i) * 36.0 - 90.0) * .pi / 180.0
                    let r = (i % 2 == 0) ? rOut : rIn
                    let x = cx + cos(angle) * r
                    let y = cy + sin(angle) * r
                    if i == 0 { p.move(to: pt(x, y)) } else { p.addLine(to: pt(x, y)) }
                }
                p.closeSubpath()
                if filled {
                    ctx.fill(p, with: .color(color))
                } else {
                    ctx.stroke(p, with: .color(color), style: st)
                }
            }
        }
        .frame(width: iconSize, height: iconSize)
    }
}

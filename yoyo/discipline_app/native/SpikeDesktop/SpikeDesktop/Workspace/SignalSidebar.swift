import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct SignalSidebar: View {
    var store: WorkspaceStore
    let palette: TerminalPalette

    @State var showSearchField = false
    @State var draggedWatchlistSymbol: String?
    @State var dragStartSidebarWidth: CGFloat?
    @State var isHoveringResizeEdge = false
    @State var alarmSubTab: Int = 0 // 0 = 策略, 1 = 单币, 2 = 记录
    @State var alarmTriggerFilter: String = "all" // all | fanshen | order_v3 | spike | other
    @State var expandedRuleId: String? = nil
    @State var onlyShowEnabledRules: Bool = false
    @State var showUnfundedPaperSignals: Bool = false
    @Namespace var alarmTabNS
    @Namespace var dockNS
    @Namespace var trendFilterNS

    var body: some View {
        HStack(spacing: 4) {
            if store.rightSidebarVisible {
                HStack(spacing: 0) {
                    // Subtle interactive drag gutter along the left edge of the sidebar panel with glowing hover/drag indicator
                    ZStack {
                        Color.clear
                        Capsule()
                            .fill(palette.accent.opacity((isHoveringResizeEdge || dragStartSidebarWidth != nil) ? 0.85 : 0.0))
                            .frame(width: 2, height: (isHoveringResizeEdge || dragStartSidebarWidth != nil) ? 96 : 36)
                            .animation(AppMotion.micro, value: isHoveringResizeEdge || dragStartSidebarWidth != nil)
                    }
                    .frame(width: 6)
                    .contentShape(Rectangle())
                    .onHover { inside in
                        isHoveringResizeEdge = inside
                        if inside { NSCursor.resizeLeftRight.push() } else { NSCursor.pop() }
                    }
                    .gesture(
                        DragGesture(minimumDistance: 1, coordinateSpace: .global)
                            .onChanged { value in
                                if dragStartSidebarWidth == nil {
                                    dragStartSidebarWidth = store.rightSidebarWidth
                                }
                                let base = dragStartSidebarWidth ?? store.rightSidebarWidth
                                let next = base - value.translation.width
                                store.rightSidebarWidth = min(440, max(264, next))
                            }
                            .onEnded { _ in
                                dragStartSidebarWidth = nil
                            }
                    )
                    panelContent
                        .frame(width: store.rightSidebarWidth)
                        .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: AppRadius.panel)
                }
                .transition(.move(edge: .trailing).combined(with: .opacity))
            }
            dockStrip
                .animation(AppMotion.snappy, value: store.activeDockTab)
                .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: AppRadius.panel)
        }
        .animation(AppMotion.drawer, value: store.rightSidebarVisible)
    }

    @ViewBuilder
    var panelContent: some View {
        switch store.activeDockTab {
        case .signals:
            watchlistAndSignalsPanel
        case .alarms:
            alarmsPanel
        case .paper:
            paperPanel
        case .booklet:
            bookletBacktestPanel
        }
    }

    // MARK: - Watchlist & Signals Panel (1:1 TradingView macOS Styling)

    var isSignalMonitorSource: Bool {
        switch store.selectedSource {
        case .monthTouch, .weekTouch, .cloud12H, .trendlineBreak: return true
        case .watchlist, .flagged, .marketAlarm: return false
        }
    }

    var hasActiveFilter: Bool {
        switch store.selectedSource {
        case .watchlist: return store.watchlistSortMode != .custom
        case .flagged: return store.watchlistSortMode != .custom || store.selectedFlagColorFilter != nil
        case .monthTouch, .weekTouch, .cloud12H: return store.onlyRecent24H || store.sideFilter != .all || store.sortMode != .timeDesc
        case .trendlineBreak: return store.onlyRecent24H || store.trendKindFilter != .all || store.sortMode != .timeDesc
        case .marketAlarm: return false
        }
    }

    var headerDisplayTitle: String {
        if store.selectedSource == .watchlist, let custom = store.activeCustomWatchlist {
            return custom.name
        }
        if store.selectedSource == .flagged {
            if let c = store.selectedFlagColorFilter {
                return c.title
            }
            return "标签列表"
        }
        return store.selectedSource.title
    }

    var watchlistAndSignalsPanel: some View {
        VStack(spacing: 0) {
            panelHeader
            quickCircleStrip
            if store.selectedSource == .flagged {
                flagColorFilterStrip
            } else if store.selectedSource == .trendlineBreak {
                trendKindFilterStrip
            }
            if showSearchField {
                searchBar
            }
            columnHeader
            if store.selectedSource == .watchlist || store.selectedSource == .flagged {
                let isFlagged = (store.selectedSource == .flagged)
                let items = isFlagged ? store.filteredFlaggedSymbols : store.filteredWatchlist
                if items.isEmpty {
                    ScrollView {
                        if isFlagged {
                            flaggedEmptyState
                        } else if let custom = store.activeCustomWatchlist {
                            customListEmptyState(custom)
                        } else {
                            VStack(spacing: 8) {
                                Text("没有匹配的合约")
                                    .font(AppFont.body(.medium))
                                    .foregroundStyle(palette.textMuted)
                            }
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 48)
                        }
                    }
                } else {
                    NativeWatchlistTableView(
                        store: store,
                        symbols: items,
                        selectedSymbol: store.activeTab.replayPayload == nil ? store.activeTab.symbol : nil,
                        isFlaggedList: isFlagged,
                        canDragReorder: !isFlagged && store.watchlistSortMode == .custom,
                        canRemoveRow: isFlagged || store.activeCustomWatchlist != nil || items.count > 1,
                        palette: palette,
                        paletteSignature: "\(store.themeMode.rawValue)-\(store.accentPreset.rawValue)-\(palette.darkChrome)-\(store.glassMode.rawValue)",
                        quoteBatchToken: store.marketBatchVersion,
                        flagToken: store.flagRevision
                    )
                }
            } else {
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(spacing: 0) {
                            activeRows
                        }
                        .padding(.vertical, 2)
                    }
                    .onChange(of: store.selectedEventId) { _, nextId in
                        if let nextId {
                            withAnimation(.easeOut(duration: 0.14)) {
                                proxy.scrollTo(nextId, anchor: .center)
                            }
                        }
                    }
                }
            }
            footerBar
        }
    }

    var panelHeader: some View {
        HStack(spacing: 4) {
            Menu {
                Button {
                    withAnimation(.spring(response: 0.2, dampingFraction: 0.9)) {
                        store.renamingCustomListId = nil
                        store.showCreateListModal = true
                    }
                } label: {
                    Label("创建新列表…", systemImage: "plus")
                }

                if let custom = store.activeCustomWatchlist, store.selectedSource == .watchlist {
                    Divider()
                    Button("重命名「\(custom.name)」…") {
                        withAnimation(.spring(response: 0.2, dampingFraction: 0.9)) {
                            store.renamingCustomListId = custom.id
                        }
                    }
                    Button(custom.starred ? "取消快捷圆圈固定" : "固定到快捷圆圈") {
                        store.toggleStarCustomWatchlist(id: custom.id)
                    }
                    Button("清空列表", role: .destructive) {
                        store.clearCustomWatchlist(id: custom.id)
                    }
                    .disabled(custom.symbols.isEmpty)
                    Button("删除列表", role: .destructive) {
                        store.deleteCustomWatchlist(id: custom.id)
                    }
                }

                Divider()
                Section("内置列表") {
                    ForEach([SignalSource.watchlist, .flagged, .monthTouch, .weekTouch, .cloud12H, .trendlineBreak]) { src in
                        Button {
                            store.selectedSource = src
                            if src == .watchlist {
                                store.activeCustomListId = nil
                            }
                        } label: {
                            HStack {
                                Text(src.title)
                                if store.selectedSource == src && (src != .watchlist || store.activeCustomListId == nil) {
                                    Image(systemName: "checkmark")
                                }
                            }
                        }
                    }
                }

                if !store.customWatchlists.isEmpty {
                    Divider()
                    Section("我的列表") {
                        ForEach(store.customWatchlists) { list in
                            Button {
                                store.selectedSource = .watchlist
                                store.activeCustomListId = list.id
                            } label: {
                                HStack {
                                    Text("\(list.name) (\(list.symbols.count))")
                                    if store.selectedSource == .watchlist && store.activeCustomListId == list.id {
                                        Image(systemName: "checkmark")
                                    }
                                }
                            }
                        }
                    }
                }

                if !store.symbolFlags.isEmpty {
                    Divider()
                    Section("按标签颜色查看") {
                        ForEach(SymbolFlagColor.allCases) { c in
                            let n = store.flagCount(for: c)
                            if n > 0 {
                                Button {
                                    store.selectedSource = .flagged
                                    store.selectedFlagColorFilter = c
                                } label: {
                                    HStack {
                                        Text("\(c.title) (\(n))")
                                        if store.selectedSource == .flagged && store.selectedFlagColorFilter == c {
                                            Image(systemName: "checkmark")
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            } label: {
                HStack(spacing: 6) {
                    if store.selectedSource == .flagged {
                        FlagRibbonShape()
                            .fill(Color(hex: (store.selectedFlagColorFilter ?? .red).hex))
                            .frame(width: 12, height: 13)
                    }
                    // Combine title + chevron cleanly with tail truncation so long names never clip left edge!
                    (
                        Text(headerDisplayTitle)
                            .font(.system(size: 14.5, weight: .semibold))
                            .foregroundStyle(palette.textPrimary)
                        + Text("  ")
                        + Text(Image(systemName: "chevron.down"))
                            .font(.system(size: 10, weight: .regular))
                            .foregroundStyle(palette.textSecondary)
                    )
                    .lineLimit(1)
                    .truncationMode(.tail)
                }
            }
            .menuStyle(.borderlessButton)
            .menuIndicator(.hidden)
            .layoutPriority(1)

            Spacer(minLength: 4)

            if isSignalMonitorSource {
                Button {
                    withAnimation(.snappy(duration: 0.20, extraBounce: 0.02)) {
                        store.onlyRecent24H.toggle()
                    }
                } label: {
                    Text("24H")
                        .font(.system(size: 10.5, weight: store.onlyRecent24H ? .semibold : .regular, design: .rounded))
                        .monospacedDigit()
                        .foregroundStyle(store.onlyRecent24H ? palette.solidActiveFg : palette.textSecondary)
                        .padding(.horizontal, 7)
                        .padding(.vertical, 3.5)
                        .background(store.onlyRecent24H ? palette.solidActiveBg : palette.rowHoverBg)
                        .overlay(
                            Capsule()
                                .stroke(store.onlyRecent24H ? Color.clear : palette.hairline, lineWidth: 1)
                        )
                        .clipShape(Capsule())
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .help(store.onlyRecent24H ? "当前仅显示最近 24 小时信号（点击显示全部）" : "点击仅显示最近 24 小时信号")
            } else {
                Button {
                    withAnimation(.snappy(duration: 0.22, extraBounce: 0.03)) {
                        store.openQuickSymbolPicker(addToWatchlist: true)
                    }
                } label: {
                    Image(systemName: "plus")
                        .font(.system(size: 16.5, weight: .ultraLight))
                        .foregroundStyle(palette.textPrimary.opacity(0.82))
                        .frame(width: 28, height: 28)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .help(store.activeCustomWatchlist.map { "添加合约到「\($0.name)」" } ?? "添加合约到 Watchlist")
            }

            Button {
                withAnimation(.easeOut(duration: 0.14)) {
                    showSearchField.toggle()
                    if !showSearchField { store.signalSearch = "" }
                }
            } label: {
                Image(systemName: "magnifyingglass")
                    .font(.system(size: 13.5, weight: .light))
                    .foregroundStyle(showSearchField ? palette.textPrimary : palette.textPrimary.opacity(0.75))
                    .frame(width: 28, height: 28)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help("过滤列表")

            Menu {
                filterAndSortMenuItems
            } label: {
                ZStack(alignment: .topTrailing) {
                    TVHollowEllipsisIcon(color: palette.textPrimary.opacity(0.78))
                        .frame(width: 18, height: 18)
                        .frame(width: 28, height: 28)
                        .contentShape(Rectangle())
                    if hasActiveFilter {
                        Circle()
                            .fill(palette.textPrimary)
                            .frame(width: 5, height: 5)
                            .offset(x: -4, y: 5)
                    }
                }
            }
            .menuStyle(.borderlessButton)
            .menuIndicator(.hidden)
            .fixedSize()
            .help("排序与筛选")
        }
        .padding(.horizontal, 12)
        .frame(height: 42)
    }

    @ViewBuilder
    var filterAndSortMenuItems: some View {
        if store.selectedSource == .watchlist || store.selectedSource == .flagged {
            Section("排序方式") {
                ForEach(WatchlistSortMode.allCases, id: \.self) { m in
                    Button {
                        store.watchlistSortMode = m
                    } label: {
                        HStack {
                            Text(m.rawValue)
                            if store.watchlistSortMode == m { Image(systemName: "checkmark") }
                        }
                    }
                }
            }
            Divider()
            if store.selectedSource == .watchlist {
                Button("恢复全部 OKX 永续 (\(store.okxTickers.count > 0 ? "\(store.okxTickers.count)" : "默认"))") {
                    store.resetWatchlistToDefault()
                }
            } else {
                Button(store.selectedFlagColorFilter == nil ? "清空全部标签" : "清空\(store.selectedFlagColorFilter!.title)", role: .destructive) {
                    store.clearFlags(color: store.selectedFlagColorFilter)
                }
                .disabled(store.filteredFlaggedSymbols.isEmpty)
            }
        } else {
            Button {
                store.onlyRecent24H.toggle()
            } label: {
                HStack {
                    Text("仅显示最近 24 小时信号")
                    if store.onlyRecent24H { Image(systemName: "checkmark") }
                }
            }
            Divider()
            if store.selectedSource == .monthTouch || store.selectedSource == .weekTouch || store.selectedSource == .cloud12H {
                Section("方向筛选") {
                    ForEach(TouchSideFilter.allCases, id: \.self) { f in
                        Button {
                            store.sideFilter = f
                        } label: {
                            HStack {
                                Text(f.rawValue)
                                if store.sideFilter == f { Image(systemName: "checkmark") }
                            }
                        }
                    }
                }
            } else if store.selectedSource == .trendlineBreak {
                Section("事件筛选") {
                    ForEach(TrendKindFilter.allCases, id: \.self) { f in
                        Button {
                            store.trendKindFilter = f
                        } label: {
                            HStack {
                                Text(f.rawValue)
                                if store.trendKindFilter == f { Image(systemName: "checkmark") }
                            }
                        }
                    }
                }
            }
            Section("排序方式") {
                ForEach(SignalSortMode.allCases, id: \.self) { mode in
                    Button {
                        store.sortMode = mode
                    } label: {
                        HStack {
                            Text(mode.rawValue)
                            if store.sortMode == mode { Image(systemName: "checkmark") }
                        }
                    }
                }
            }
            let hiddenN = store.hiddenSignalCount(for: store.selectedSource)
            if hiddenN > 0 {
                Divider()
                Button("恢复已移除的 \(hiddenN) 条信号") {
                    store.restoreHiddenSignals(for: store.selectedSource)
                }
            }
        }
    }

    /// 1:1 TradingView circular quick-source strip (28×28 generous discs with large bold ribbon flag):
    /// `[ W ] [ 🚩 ] [ 月 ] [ 周 ] [ 云 ] [ 趋 ]` + any starred user-created custom watchlists
    var quickCircleStrip: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach([SignalSource.watchlist, .flagged, .monthTouch, .weekTouch, .cloud12H, .trendlineBreak]) { src in
                    let active = (store.selectedSource == src) && (src != .watchlist || store.activeCustomListId == nil)
                    Button {
                        withAnimation(.snappy(duration: 0.20, extraBounce: 0.02)) {
                            if src == .flagged && store.selectedSource == .flagged {
                                store.selectedFlagColorFilter = nil
                            } else {
                                store.selectedSource = src
                                if src == .watchlist {
                                    store.activeCustomListId = nil
                                }
                            }
                        }
                    } label: {
                        if src == .flagged {
                            let flagTint = Color(hex: (store.selectedFlagColorFilter ?? .red).hex)
                            ZStack {
                                Circle()
                                    .fill(active ? palette.solidActiveBg : palette.rowHoverBg)
                                FlagRibbonShape()
                                    .fill(flagTint)
                                    .frame(width: 13, height: 14)
                            }
                            .frame(width: 28, height: 28)
                            .overlay(
                                Circle()
                                    .stroke(active ? Color.clear : palette.textMuted.opacity(0.6), lineWidth: 1)
                            )
                        } else {
                            Text(src.shortGlyph)
                                .font(.system(size: 12, weight: active ? .bold : .medium))
                                .foregroundStyle(active ? palette.solidActiveFg : palette.textSecondary)
                                .frame(width: 28, height: 28)
                                .background(active ? palette.solidActiveBg : palette.rowHoverBg)
                                .overlay(
                                    Circle()
                                        .stroke(active ? Color.clear : palette.textMuted.opacity(0.6), lineWidth: 1)
                                )
                                .clipShape(Circle())
                        }
                    }
                    .buttonStyle(.plain)
                    .fastTooltip(src == .flagged ? "标签列表 (\(store.flagCount()))" : src.title, edge: .bottom, darkChrome: palette.darkChrome)
                }

                ForEach(store.customWatchlists.filter(\.starred)) { list in
                    let active = (store.selectedSource == .watchlist && store.activeCustomListId == list.id)
                    let glyph = String(list.name.prefix(1)).uppercased()
                    Button {
                        store.selectedSource = .watchlist
                        store.activeCustomListId = list.id
                    } label: {
                        Text(glyph.isEmpty ? "★" : glyph)
                            .font(.system(size: 11.5, weight: active ? .bold : .medium))
                            .foregroundStyle(active ? palette.solidActiveFg : palette.textSecondary)
                            .frame(width: 28, height: 28)
                            .background(active ? palette.solidActiveBg : palette.rowHoverBg)
                            .overlay(
                                Circle()
                                    .stroke(active ? Color.clear : palette.textMuted.opacity(0.6), lineWidth: 1)
                            )
                            .clipShape(Circle())
                    }
                    .buttonStyle(.plain)
                    .fastTooltip("\(list.name) (\(list.symbols.count))", edge: .bottom, darkChrome: palette.darkChrome)
                    .contextMenu {
                        Button("重命名…") { store.renamingCustomListId = list.id }
                        Button("取消固定") { store.toggleStarCustomWatchlist(id: list.id) }
                        Divider()
                        Button("删除列表", role: .destructive) { store.deleteCustomWatchlist(id: list.id) }
                    }
                }
            }
            .padding(.horizontal, 12)
        }
        .padding(.bottom, 9)
    }

    var flagColorFilterStrip: some View {
        HStack(spacing: 4) {
            Button {
                store.selectedFlagColorFilter = nil
            } label: {
                Text("全部 \(store.flagCount())")
                    .font(.system(size: 10.5, weight: store.selectedFlagColorFilter == nil ? .semibold : .regular))
                    .monospacedDigit()
                    .foregroundStyle(store.selectedFlagColorFilter == nil ? palette.controlActiveFg : palette.textSecondary)
                    .padding(.horizontal, 7)
                    .padding(.vertical, 3)
                    .background(store.selectedFlagColorFilter == nil ? palette.controlActiveBg : Color.clear)
                    .clipShape(RoundedRectangle(cornerRadius: 4))
            }
            .buttonStyle(.plain)

            ForEach(SymbolFlagColor.allCases) { c in
                let count = store.flagCount(for: c)
                let sel = (store.selectedFlagColorFilter == c)
                if count > 0 || sel {
                    Button {
                        store.selectedFlagColorFilter = sel ? nil : c
                    } label: {
                        HStack(spacing: 3) {
                            FlagRibbonShape()
                                .fill(Color(hex: c.hex))
                                .frame(width: 7.5, height: 8.5)
                            Text("\(count)")
                                .font(.system(size: 10.5, weight: sel ? .semibold : .regular))
                                .monospacedDigit()
                                .foregroundStyle(sel ? palette.controlActiveFg : palette.textSecondary)
                        }
                        .padding(.horizontal, 6)
                        .padding(.vertical, 3)
                        .background(sel ? palette.controlActiveBg : Color.clear)
                        .clipShape(RoundedRectangle(cornerRadius: 4))
                    }
                    .buttonStyle(.plain)
                    .help(c.title)
                }
            }
            Spacer()
        }
        .padding(.horizontal, 10)
        .padding(.bottom, 6)
    }

    /// Direct one-click Break vs Touch filter strip for the 4H trendline signal list.
    var trendKindFilterStrip: some View {
        let q = store.signalSearch.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        let cutoff24HMs = store.onlyRecent24H ? (Date().timeIntervalSince1970 * 1000.0 - 86_400_000.0) : 0
        let scoped = store.trendlineBreaks.filter { row in
            if store.isSignalHidden(source: .trendlineBreak, id: row.eventId) { return false }
            if store.onlyRecent24H && row.confirmedMs < cutoff24HMs { return false }
            return q.isEmpty || row.symbol.uppercased().contains(q)
        }
        let breakCount = scoped.filter { $0.kind != "touch" }.count
        let touchCount = scoped.filter { $0.kind == "touch" }.count
        let totalCount = scoped.count

        let options: [(TrendKindFilter, String, Int, Color)] = [
            (.all, "全部", totalCount, palette.textPrimary),
            (.breakOnly, "突破", breakCount, palette.bull),
            (.touchOnly, "触达", touchCount, palette.warn),
        ]

        return HStack(spacing: 4) {
            ForEach(options, id: \.0) { kind, label, count, tint in
                let active = (store.trendKindFilter == kind)
                Button {
                    withAnimation(AppMotion.snappy) {
                        store.trendKindFilter = kind
                    }
                } label: {
                    HStack(spacing: 4) {
                        if kind != .all {
                            Circle()
                                .fill(tint)
                                .frame(width: 5.5, height: 5.5)
                        }
                        Text(label)
                            .font(.system(size: 10.5, weight: active ? .semibold : .medium))
                            .foregroundStyle(active ? (kind == .all ? palette.textPrimary : tint) : palette.textSecondary)
                        Text("\(count)")
                            .font(.system(size: 9.5, weight: .semibold, design: .monospaced))
                            .monospacedDigit()
                            .foregroundStyle(active ? (kind == .all ? palette.textPrimary : tint) : palette.textMuted)
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 4)
                    .background {
                        if active {
                            RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous)
                                .fill(kind == .all ? palette.controlActiveBg : tint.opacity(palette.darkChrome ? 0.18 : 0.13))
                                .overlay(
                                    RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous)
                                        .stroke(kind == .all ? palette.hairline : tint.opacity(0.45), lineWidth: 0.8)
                                )
                                .matchedGeometryEffect(id: "trendKindPill", in: trendFilterNS)
                        }
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
        }
        .padding(2.5)
        .background(palette.controlTrackBg)
        .clipShape(RoundedRectangle(cornerRadius: AppRadius.card, style: .continuous))
        .padding(.horizontal, 10)
        .padding(.bottom, 6)
    }

    var searchBar: some View {
        HStack(spacing: 6) {
            TextField("过滤合约，如 BTC / ETH…", text: Binding(get: { store.signalSearch }, set: { store.signalSearch = $0 }))
                .textFieldStyle(.plain)
                .font(.system(size: 11.5))
                .foregroundStyle(palette.textPrimary)
            if !store.signalSearch.isEmpty {
                Button { store.signalSearch = "" } label: {
                    Image(systemName: "xmark.circle.fill")
                        .font(.system(size: 11))
                        .foregroundStyle(palette.textMuted)
                }
                .buttonStyle(.plain)
            }
        }
        .padding(.horizontal, 9)
        .padding(.vertical, 5)
        .background(palette.rowHoverBg)
        .overlay(RoundedRectangle(cornerRadius: 5).stroke(palette.hairline, lineWidth: 1))
        .clipShape(RoundedRectangle(cornerRadius: 5))
        .padding(.horizontal, 12)
        .padding(.bottom, 8)
    }

    var columnHeader: some View {
        let isSymbolList = (store.selectedSource == .watchlist || store.selectedSource == .flagged)
        let symArrow: String? = isSymbolList
            ? (store.watchlistSortMode == .symbolAsc ? "arrow.up" : (store.watchlistSortMode == .symbolDesc ? "arrow.down" : nil))
            : (store.sortMode == .symbolAsc ? "arrow.up" : (store.sortMode == .symbolDesc ? "arrow.down" : nil))
        let priceArrow: String? = isSymbolList
            ? (store.watchlistSortMode == .priceDesc ? "arrow.down" : (store.watchlistSortMode == .priceAsc ? "arrow.up" : nil))
            : (store.sortMode == .priceDesc ? "arrow.down" : (store.sortMode == .priceAsc ? "arrow.up" : nil))
        let chgArrow: String? = isSymbolList
            ? (store.watchlistSortMode == .changeDesc ? "arrow.down" : (store.watchlistSortMode == .changeAsc ? "arrow.up" : nil))
            : (store.sortMode == .changeDesc ? "arrow.down" : (store.sortMode == .changeAsc ? "arrow.up" : nil))

        return HStack(spacing: 0) {
            // Unified left-edge flag filter shortcut across ALL 6 list views
            Button {
                store.selectedSource = (store.selectedSource == .flagged) ? .watchlist : .flagged
            } label: {
                FlagRibbonShape()
                    .fill(store.selectedSource == .flagged ? Color(hex: (store.selectedFlagColorFilter ?? .red).hex) : palette.textMuted.opacity(0.65))
                    .frame(width: 11, height: 12)
                    .frame(width: 16, height: 22, alignment: .leading)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .fastTooltip(store.selectedSource == .flagged ? "返回全部 OKX 永续" : "查看标签列表 (\(store.flagCount()))", edge: .bottom, darkChrome: palette.darkChrome)

            sortableHeaderButton(title: "商品", arrow: symArrow, alignment: .leading) {
                if isSymbolList {
                    store.cycleWatchlistSort(column: .symbol)
                } else {
                    store.cycleSignalSort(column: .symbol)
                }
            }

            Spacer(minLength: 4)

            // Unified middle price column across ALL 6 lists
            sortableHeaderButton(title: "最新价", arrow: priceArrow, alignment: .trailing) {
                if isSymbolList {
                    store.cycleWatchlistSort(column: .price)
                } else {
                    store.cycleSignalSort(column: .price)
                }
            }
            .frame(width: 74, alignment: .trailing)

            // Right column: 涨跌% (Watchlist / Flagged / 月 / 趋), 评分 (周), 盈亏比 (云)
            if store.selectedSource == .weekTouch {
                sortableHeaderButton(
                    title: "评分",
                    arrow: store.sortMode == .scoreDesc ? "arrow.down" : (store.sortMode == .timeAsc ? "arrow.up" : nil),
                    alignment: .trailing
                ) {
                    store.sortMode = (store.sortMode == .scoreDesc) ? .timeDesc : .scoreDesc
                }
                .frame(width: 58, alignment: .trailing)
            } else if store.selectedSource == .cloud12H {
                sortableHeaderButton(
                    title: "盈亏比",
                    arrow: store.sortMode == .scoreDesc ? "arrow.down" : (store.sortMode == .timeAsc ? "arrow.up" : nil),
                    alignment: .trailing
                ) {
                    store.sortMode = (store.sortMode == .scoreDesc) ? .timeDesc : .scoreDesc
                }
                .frame(width: 58, alignment: .trailing)
            } else {
                sortableHeaderButton(title: "涨跌%", arrow: chgArrow, alignment: .trailing) {
                    if isSymbolList {
                        store.cycleWatchlistSort(column: .change)
                    } else {
                        store.cycleSignalSort(column: .change)
                    }
                }
                .frame(width: 58, alignment: .trailing)
            }
        }
        .font(.system(size: 12.5, weight: .regular))
        .foregroundStyle(palette.textMuted)
        .padding(.leading, 5)
        .padding(.trailing, 10)
        .padding(.vertical, 6)
        .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline).frame(height: 1) }
    }

    func sortableHeaderButton(
        title: String,
        arrow: String?,
        alignment: Alignment,
        action: @escaping () -> Void
    ) -> some View {
        Button {
            withAnimation(.easeOut(duration: 0.14)) {
                action()
            }
        } label: {
            HStack(spacing: 3) {
                if alignment == .trailing, let arrow {
                    Image(systemName: arrow)
                        .font(.system(size: 8.5, weight: .bold))
                        .foregroundStyle(palette.textPrimary)
                }
                Text(title)
                    .foregroundStyle(arrow != nil ? palette.textPrimary : palette.textMuted)
                if alignment == .leading, let arrow {
                    Image(systemName: arrow)
                        .font(.system(size: 8.5, weight: .bold))
                        .foregroundStyle(palette.textPrimary)
                }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .fastTooltip("点击按「\(title)」排序", edge: .bottom, darkChrome: palette.darkChrome)
    }

    @ViewBuilder
    var activeRows: some View {
        switch store.selectedSource {
        case .watchlist:
            let items = store.filteredWatchlist
            if items.isEmpty, let custom = store.activeCustomWatchlist {
                customListEmptyState(custom)
            } else {
                ForEach(items, id: \.self) { sym in
                    watchlistRow(sym, isFlaggedList: false)
                }
            }
        case .flagged:
            let items = store.filteredFlaggedSymbols
            if items.isEmpty {
                flaggedEmptyState
            } else {
                ForEach(items, id: \.self) { sym in
                    watchlistRow(sym, isFlaggedList: true)
                }
            }
        case .monthTouch:
            let items = store.filteredMonthTouches
            if items.isEmpty && store.onlyRecent24H {
                recent24HEmptyState
            } else if items.isEmpty && store.hiddenSignalCount(for: .monthTouch) > 0 {
                hiddenSignalsEmptyState(for: .monthTouch)
            } else {
                ForEach(items) { item in
                    touchRow(item, isMonth: true)
                }
            }
        case .weekTouch:
            let items = store.filteredWeekTouches
            if items.isEmpty && store.onlyRecent24H {
                recent24HEmptyState
            } else if items.isEmpty && store.hiddenSignalCount(for: .weekTouch) > 0 {
                hiddenSignalsEmptyState(for: .weekTouch)
            } else {
                ForEach(items) { item in
                    touchRow(item, isMonth: false)
                }
            }
        case .cloud12H:
            let items = store.filteredCloudSignals
            if items.isEmpty && store.onlyRecent24H {
                recent24HEmptyState
            } else if items.isEmpty && store.hiddenSignalCount(for: .cloud12H) > 0 {
                hiddenSignalsEmptyState(for: .cloud12H)
            } else {
                ForEach(items) { item in
                    cloudRow(item)
                }
            }
        case .trendlineBreak:
            let items = store.filteredTrendlines
            if items.isEmpty && store.onlyRecent24H {
                recent24HEmptyState
            } else if items.isEmpty && store.hiddenSignalCount(for: .trendlineBreak) > 0 {
                hiddenSignalsEmptyState(for: .trendlineBreak)
            } else {
                ForEach(items) { item in
                    trendlineRow(item)
                }
            }
        case .marketAlarm:
            EmptyView()
        }
    }

    var recent24HEmptyState: some View {
        VStack(spacing: 10) {
            Image(systemName: "clock.badge.checkmark")
                .font(.system(size: 20, weight: .light))
                .foregroundStyle(palette.textMuted)
            Text("最近 24 小时内暂无信号")
                .font(.system(size: 12.5, weight: .semibold))
                .foregroundStyle(palette.textPrimary)
            Button {
                withAnimation(.snappy(duration: 0.20)) {
                    store.onlyRecent24H = false
                }
            } label: {
                Text("显示全部历史信号")
                    .font(.system(size: 11.5, weight: .medium))
                    .foregroundStyle(palette.textPrimary)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 5)
                    .background(palette.rowHoverBg)
                    .overlay(RoundedRectangle(cornerRadius: 6).stroke(palette.hairline, lineWidth: 1))
                    .clipShape(RoundedRectangle(cornerRadius: 6))
            }
            .buttonStyle(.plain)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 48)
        .padding(.horizontal, 16)
    }

    func hiddenSignalsEmptyState(for source: SignalSource) -> some View {
        let n = store.hiddenSignalCount(for: source)
        return VStack(spacing: 10) {
            Image(systemName: "eye.slash")
                .font(.system(size: 19, weight: .light))
                .foregroundStyle(palette.textMuted)
            Text("当前列表信号已全部移除")
                .font(.system(size: 12.5, weight: .semibold))
                .foregroundStyle(palette.textPrimary)
            Button {
                withAnimation(.snappy(duration: 0.18)) {
                    store.restoreHiddenSignals(for: source)
                }
            } label: {
                Text("恢复已移除的 \(n) 条信号")
                    .font(.system(size: 11.5, weight: .medium))
                    .foregroundStyle(palette.textPrimary)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 5)
                    .background(palette.rowHoverBg)
                    .overlay(RoundedRectangle(cornerRadius: 6).stroke(palette.hairline, lineWidth: 1))
                    .clipShape(RoundedRectangle(cornerRadius: 6))
            }
            .buttonStyle(.plain)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 48)
        .padding(.horizontal, 16)
    }

    func customListEmptyState(_ list: CustomWatchlist) -> some View {
        VStack(spacing: 10) {
            Image(systemName: "list.star")
                .font(.system(size: 20, weight: .light))
                .foregroundStyle(palette.textMuted)
            Text("「\(list.name)」还是空的")
                .font(.system(size: 12.5, weight: .semibold))
                .foregroundStyle(palette.textPrimary)
            Text("点右上角「+」或在任意币种右键添加进来")
                .font(.system(size: 11))
                .foregroundStyle(palette.textMuted)
                .multilineTextAlignment(.center)
            Button {
                withAnimation(.spring(response: 0.22, dampingFraction: 0.88)) {
                    store.openQuickSymbolPicker(addToWatchlist: true)
                }
            } label: {
                Text("+ 添加合约")
                    .font(.system(size: 11.5, weight: .semibold))
                    .foregroundStyle(palette.solidActiveFg)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 5)
                    .background(palette.solidActiveBg)
                    .clipShape(RoundedRectangle(cornerRadius: 6))
            }
            .buttonStyle(.plain)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 44)
        .padding(.horizontal, 16)
    }

    var flaggedEmptyState: some View {
        VStack(spacing: 8) {
            FlagRibbonShape()
                .fill(Color(hex: (store.selectedFlagColorFilter ?? .red).hex).opacity(0.8))
                .frame(width: 16, height: 18)
            Text("暂无标签合约")
                .font(.system(size: 12.5, weight: .semibold))
                .foregroundStyle(palette.textPrimary)
            Text("点击图表标题旁小旗、列表行左侧小旗\n或按 ⌥Return 即可加入标签列表")
                .font(.system(size: 11))
                .multilineTextAlignment(.center)
                .foregroundStyle(palette.textMuted)
                .lineSpacing(3)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 48)
        .padding(.horizontal, 16)
    }

    // MARK: - Shared TradingView Row Primitives (Used Across ALL 6 Lists)

    /// Reusable left-edge TradingView ribbon flag control for Watchlist, Flagged, 月, 周, 云, and 趋.
    /// Uses native lightweight `.help` (zero per-row `NSViewRepresentable` allocation!) so 120Hz scrolling stays silky-smooth.
    func flagRibbonCell(for symbol: String, hovered: Bool, height: CGFloat) -> some View {
        let flag = store.flagColor(for: symbol)
        return Button {
            withAnimation(.snappy(duration: 0.14)) {
                store.toggleFlag(for: symbol)
            }
        } label: {
            FlagRibbonShape()
                .fill(flag.map { Color(hex: $0.hex) } ?? (hovered ? palette.textMuted.opacity(0.68) : Color.clear))
                .frame(width: 11, height: 12)
                .frame(width: 14, height: height, alignment: .leading)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help(flag == nil ? "标红加入标签列表 (右键整行选 5 色)" : "已标\(flag!.shortName)旗 (单击取消 · 右键整行换色)")
    }

    /// High-FPS symbol label: crisp TradingView weight with zero offscreen `.mask(LinearGradient)` GPU passes during scrolling.
    func fadingSymbolText(_ text: String, size: CGFloat = 12.5) -> some View {
        Text(text)
            .font(.system(size: size, weight: .regular))
            .tracking(-0.15)
            .foregroundStyle(palette.textPrimary)
            .lineLimit(1)
            .truncationMode(.tail)
            .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// TradingView signature per-digit tick highlight: unchanged leading prefix stays calm neutral,
    /// changed trailing digits glow crisp green/red.
    func priceDiffText(symbol: String, price: Double?, fontSize: CGFloat = 12.5) -> some View {
        let formatted = PriceFormatter.format(price)
        let diff = store.rawPriceTickDiffs[symbol.uppercased()]
        let split = PriceFormatter.diffSplit(previous: diff?.previousText, current: formatted)
        let highlightColor: Color = {
            guard let dir = diff?.direction, !split.changed.isEmpty else { return palette.textPrimary }
            return dir > 0 ? palette.bull : palette.bear
        }()

        return (
            Text(split.prefix).foregroundColor(palette.textPrimary)
            + Text(split.changed).foregroundColor(highlightColor)
        )
        .font(.system(size: fontSize, weight: .regular))
        .monospacedDigit()
        .lineLimit(1)
        .minimumScaleFactor(0.76)
    }

    func changePctText(_ pct: Double?, showSign: Bool = false, fontSize: CGFloat = 13.0) -> some View {
        Group {
            if let pct {
                let raw = showSign ? String(format: "%+.2f%%", pct) : String(format: "%.2f%%", pct)
                let txt = raw.replacingOccurrences(of: "-", with: "\u{2212}")
                Text(txt)
                    .font(.system(size: fontSize, weight: .regular))
                    .monospacedDigit()
                    .foregroundStyle(pct >= 0 ? palette.bull : palette.bear)
                    .lineLimit(1)
                    .minimumScaleFactor(0.82)
            } else {
                Text("—")
                    .font(.system(size: fontSize, weight: .regular))
                    .foregroundStyle(palette.textMuted)
            }
        }
    }

    @ViewBuilder
    func unifiedRowContextMenu(
        symbol: String,
        price: Double?,
        isFlaggedList: Bool = false,
        isWatchlist: Bool = false,
        onOpenCurrent: @escaping () -> Void,
        onOpenNewTab: @escaping () -> Void,
        onRemoveFromList: (() -> Void)? = nil
    ) -> some View {
        Button("在当前标签页看图") { onOpenCurrent() }
        Button("在新标签页打开") { onOpenNewTab() }
        Divider()
        flagContextMenu(for: symbol)
        Menu("添加到我的列表") {
            ForEach(store.customWatchlists) { list in
                let included = list.symbols.contains(symbol.uppercased())
                Button {
                    store.addSymbol(symbol, toCustomList: list.id)
                } label: {
                    HStack {
                        Text(list.name)
                        if included { Image(systemName: "checkmark") }
                    }
                }
            }
            if !store.customWatchlists.isEmpty {
                Divider()
            }
            Button("创建新列表…") {
                store.renamingCustomListId = nil
                store.showCreateListModal = true
            }
        }
        Button("添加价格报警…") { store.openPriceAlertCreator(symbol: symbol, price: price, mode: .price) }
        Button("添加条件报警（勾叉 ✓× / 趋势线）…") { store.openPriceAlertCreator(symbol: symbol, price: price, mode: .condition) }
        let fhStatus = store.fullHistoryStatus(for: symbol)
        let fhLabel: String = {
            if let fhStatus, fhStatus.isReady {
                return "✓ 全历史已离线（点击增量同步）"
            }
            if let fhStatus, fhStatus.isSyncing {
                return "↻ 全历史离线同步中 (\(Int(fhStatus.progressPct.rounded()))%)"
            }
            return "离线下载全历史 K 线"
        }()
        Button(fhLabel) {
            Task { await store.requestOfflineFullHistory(symbol: symbol) }
        }
        Button("复制合约名 (\(PriceFormatter.tabSymbol(symbol)))") {
            let pb = NSPasteboard.general
            pb.clearContents()
            pb.setString(PriceFormatter.tabSymbol(symbol), forType: .string)
            store.showToast("已复制 \(PriceFormatter.tabSymbol(symbol))")
        }
        Divider()
        if isWatchlist {
            Button("置顶到 Watchlist 最前") { store.pinWatchlistSymbol(symbol) }
            Button("上移一位") { store.moveWatchlistSymbol(symbol, by: -1) }
            Button("下移一位") { store.moveWatchlistSymbol(symbol, by: 1) }
            Divider()
            Button("从 Watchlist 隐藏", role: .destructive) { store.removeFromWatchlist(symbol) }
        } else if isFlaggedList {
            Button("置顶到 Watchlist 最前") { store.pinWatchlistSymbol(symbol) }
            Button("移出标签列表", role: .destructive) { store.setFlag(nil, for: symbol) }
        } else {
            Button("置顶到 Watchlist 最前") { store.pinWatchlistSymbol(symbol) }
            if let onRemoveFromList {
                Divider()
                Button("从此列表移除", role: .destructive) { onRemoveFromList() }
            }
        }
    }

    /// 1:1 TradingView hover trash overlay shared across Watchlist and all signal lists (月 / 周 / 云 / 趋).
    @ViewBuilder
    func hoverTrashOverlay(
        hovered: Bool,
        fadeBase: Color,
        height: CGFloat = 34,
        help: String,
        action: @escaping () -> Void
    ) -> some View {
        if hovered {
            HStack(spacing: 0) {
                LinearGradient(
                    colors: [fadeBase.opacity(0.0), fadeBase.opacity(0.95), fadeBase],
                    startPoint: .leading,
                    endPoint: .trailing
                )
                .frame(width: 24, height: height)
                .allowsHitTesting(false)

                Button {
                    withAnimation(.snappy(duration: 0.16)) {
                        action()
                    }
                } label: {
                    Image(systemName: "trash")
                        .font(.system(size: 13, weight: .light))
                        .foregroundStyle(palette.textSecondary)
                        .frame(width: 24, height: height, alignment: .trailing)
                        .background(fadeBase)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .help(help)
            }
        }
    }

    // MARK: - TradingView-Exact Watchlist & Flagged Row (34px Crisp Density -> ~20-21 Rows Per Pane)

    func watchlistRow(_ symbol: String, isFlaggedList: Bool) -> some View {
        let selected = (store.activeTab.symbol == symbol && store.activeTab.replayPayload == nil)
        let ticker = store.okxTickers[symbol]
        let price = store.marketQuotes[symbol] ?? ticker?.last
        let chg = ticker?.change24hPct
        let canRemove = isFlaggedList || store.activeCustomWatchlist != nil || store.watchlistSymbols.count > 1 || !store.okxTickers.isEmpty
        let fadeBase: Color = selected ? palette.rowSelectedBg : palette.rowHoverBg

        return IsolatedHoverRow(selected: selected, palette: palette, height: 34) { hovered in
            HStack(spacing: 6) {
                flagRibbonCell(for: symbol, hovered: hovered, height: 34)

                CoinAvatarView(symbol: symbol, size: 20)

                fadingSymbolText(PriceFormatter.tabSymbol(symbol), size: 13.0)
                    .layoutPriority(2)

                priceDiffText(symbol: symbol, price: price, fontSize: 13.0)
                    .frame(width: 74, alignment: .trailing)

                // 1:1 TradingView hover delete on far right edge: smoothly fades over the trailing edge of change% without shifting any column!
                ZStack(alignment: .trailing) {
                    changePctText(chg, showSign: false, fontSize: 13.0)
                        .frame(width: 58, alignment: .trailing)

                    if hovered && canRemove {
                        HStack(spacing: 0) {
                            LinearGradient(
                                colors: [fadeBase.opacity(0.0), fadeBase.opacity(0.95), fadeBase],
                                startPoint: .leading,
                                endPoint: .trailing
                            )
                            .frame(width: 24, height: 28)
                            .allowsHitTesting(false)

                            Button {
                                withAnimation(.snappy(duration: 0.16)) {
                                    if isFlaggedList {
                                        store.setFlag(nil, for: symbol)
                                    } else {
                                        store.removeFromWatchlist(symbol)
                                    }
                                }
                            } label: {
                                Image(systemName: "trash")
                                    .font(.system(size: 13, weight: .light))
                                    .foregroundStyle(palette.textSecondary)
                                    .frame(width: 24, height: 28, alignment: .trailing)
                                    .background(fadeBase)
                                    .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                            .help(isFlaggedList ? "移出标签列表" : (store.activeCustomWatchlist != nil ? "从此列表移除" : "从列表隐藏"))
                        }
                    }
                }
                .frame(width: 58, alignment: .trailing)
            }
        }
        .id(symbol)
        .onTapGesture {
            store.activeTab.setSymbol(symbol)
        }
        .onDrag {
            guard !isFlaggedList else { return NSItemProvider() }
            draggedWatchlistSymbol = symbol
            return NSItemProvider(object: symbol as NSString)
        }
        .onDrop(of: [.plainText], delegate: WatchlistReorderDropDelegate(
            targetSymbol: symbol,
            isEnabled: !isFlaggedList,
            draggedSymbol: $draggedWatchlistSymbol,
            store: store
        ))
        .contextMenu {
            unifiedRowContextMenu(
                symbol: symbol,
                price: price,
                isFlaggedList: isFlaggedList,
                isWatchlist: !isFlaggedList,
                onOpenCurrent: { store.activeTab.setSymbol(symbol) },
                onOpenNewTab: { store.openTab(symbol: symbol, period: store.activeTab.period) }
            )
        }
    }

    @ViewBuilder
    func flagContextMenu(for symbol: String) -> some View {
        let current = store.flagColor(for: symbol)
        Menu(current == nil ? "标记标签" : "更改标签 (\(current!.title))") {
            ForEach(SymbolFlagColor.allCases) { c in
                Button {
                    store.setFlag(c, for: symbol)
                } label: {
                    HStack {
                        Text(c.title)
                        if current == c { Image(systemName: "checkmark") }
                    }
                }
            }
            if current != nil {
                Divider()
                Button("取消标签", role: .destructive) {
                    store.setFlag(nil, for: symbol)
                }
            }
        }
    }

    // MARK: - Unified Signal Rows (Shared Watchlist Aesthetic + Flagging + Digit-Diff Live Price)

    func touchRow(_ item: TouchReclaimItem, isMonth: Bool) -> some View {
        let source: SignalSource = isMonth ? .monthTouch : .weekTouch
        let selected = (store.selectedEventId == item.eventId)
        let ticker = store.okxTickers[item.symbol]
        let price = store.rawQuotesSnapshot[item.symbol] ?? ticker?.last ?? item.level
        let chg = ticker?.change24hPct
        let fadeBase: Color = selected ? palette.rowSelectedBg : palette.rowHoverBg

        return IsolatedHoverRow(selected: selected, palette: palette, height: 42) { hovered in
            HStack(spacing: 6) {
                flagRibbonCell(for: item.symbol, hovered: hovered, height: 42)

                CoinAvatarView(symbol: item.symbol, size: 20)

                VStack(alignment: .leading, spacing: 2.5) {
                    HStack(spacing: 4) {
                        Text(PriceFormatter.shortSymbol(item.symbol))
                            .font(.system(size: 13.0, weight: .regular))
                            .tracking(-0.15)
                            .foregroundStyle(palette.textPrimary)
                            .lineLimit(1)
                        Text(item.isUpper ? "上" : "下")
                            .font(.system(size: 10, weight: .regular))
                            .foregroundStyle(item.isUpper ? palette.bear : palette.bull)
                            .fixedSize()
                        Spacer(minLength: 0)
                    }
                    HStack(spacing: 4) {
                        Text(PriceFormatter.shanghaiShort(ms: item.eventMs))
                            .font(.system(size: 10.0, weight: .regular))
                            .monospacedDigit()
                            .foregroundStyle(palette.textMuted)
                            .lineLimit(1)
                            .minimumScaleFactor(0.82)
                            .fixedSize(horizontal: true, vertical: false)
                        HStack(spacing: 2.5) {
                            reclaimDot(item.reclaims?["1H"], label: "1")
                            reclaimDot(item.reclaims?["4H"], label: "4")
                            reclaimDot(item.reclaims?["12H"], label: "12")
                        }
                        Spacer(minLength: 0)
                    }
                }
                .layoutPriority(2)

                priceDiffText(symbol: item.symbol, price: price, fontSize: 13.0)
                    .frame(width: 74, alignment: .trailing)

                ZStack(alignment: .trailing) {
                    VStack(alignment: .trailing, spacing: 2) {
                        if isMonth {
                            changePctText(chg, showSign: false, fontSize: 13.0)
                        } else {
                            let s = item.score
                            let hi = (s ?? 0) >= 0.5
                            Text(s.map { String(format: "%.2f", $0) } ?? "—")
                                .font(.system(size: 13.0, weight: hi ? .medium : .regular))
                                .monospacedDigit()
                                .foregroundStyle(hi ? palette.warn : palette.textSecondary)
                                .lineLimit(1)
                            if let chg {
                                Text(String(format: "%+.1f%%", chg).replacingOccurrences(of: "-", with: "\u{2212}"))
                                    .font(.system(size: 10.5, weight: .regular))
                                    .monospacedDigit()
                                    .foregroundStyle((chg >= 0 ? palette.bull : palette.bear).opacity(0.85))
                                    .lineLimit(1)
                            }
                        }
                    }
                    .frame(width: 58, alignment: .trailing)

                    hoverTrashOverlay(hovered: hovered, fadeBase: fadeBase, height: 34, help: "从\(source.title)移除") {
                        store.dismissSignal(source: source, id: item.eventId, symbol: item.symbol)
                    }
                }
                .frame(width: 58, alignment: .trailing)
            }
        }
        .id(item.eventId)
        .onTapGesture {
            store.selectMonthOrWeekTouch(item, isMonth: isMonth)
        }
        .contextMenu {
            unifiedRowContextMenu(
                symbol: item.symbol,
                price: price,
                onOpenCurrent: { store.selectMonthOrWeekTouch(item, isMonth: isMonth) },
                onOpenNewTab: {
                    let t = item.eventMs > 0 ? item.eventMs / 1000.0 : nil
                    store.openTab(symbol: item.symbol, period: store.activeTab.period, focusTime: t)
                },
                onRemoveFromList: {
                    store.dismissSignal(source: source, id: item.eventId, symbol: item.symbol)
                }
            )
        }
    }

    func reclaimDot(_ cell: ReclaimCell?, label: String) -> some View {
        let status = cell?.status ?? "unavailable"
        let color: Color = {
            switch status {
            case "reclaimed": return palette.bull
            case "pending": return palette.warn
            case "not_reclaimed": return palette.bear.opacity(0.65)
            default: return palette.textMuted.opacity(0.32)
            }
        }()
        return Circle()
            .fill(color)
            .frame(width: 4.5, height: 4.5)
    }

    func cloudRow(_ item: CloudSignalItem) -> some View {
        let selected = (store.selectedEventId == item.id)
        let ticker = store.okxTickers[item.symbol]
        let price = store.rawQuotesSnapshot[item.symbol] ?? ticker?.last ?? item.entry ?? item.confirmationClose
        let chg = ticker?.change24hPct
        let fadeBase: Color = selected ? palette.rowSelectedBg : palette.rowHoverBg

        return IsolatedHoverRow(selected: selected, palette: palette, height: 42) { hovered in
            HStack(spacing: 6) {
                flagRibbonCell(for: item.symbol, hovered: hovered, height: 42)

                CoinAvatarView(symbol: item.symbol, size: 20)

                VStack(alignment: .leading, spacing: 2.5) {
                    HStack(spacing: 4) {
                        Text(PriceFormatter.shortSymbol(item.symbol))
                            .font(.system(size: 13.0, weight: .regular))
                            .tracking(-0.15)
                            .foregroundStyle(palette.textPrimary)
                            .lineLimit(1)
                        Text(item.side >= 0 ? "多" : "空")
                            .font(.system(size: 10, weight: .regular))
                            .foregroundStyle(item.side >= 0 ? palette.bull : palette.bear)
                            .fixedSize()
                        Spacer(minLength: 0)
                    }
                    Text(PriceFormatter.shanghaiShort(ms: item.confirmedMs))
                        .font(.system(size: 10.5, weight: .regular))
                        .monospacedDigit()
                        .foregroundStyle(palette.textMuted)
                        .lineLimit(1)
                }
                .layoutPriority(2)

                priceDiffText(symbol: item.symbol, price: price, fontSize: 13.0)
                    .frame(width: 74, alignment: .trailing)

                ZStack(alignment: .trailing) {
                    VStack(alignment: .trailing, spacing: 2) {
                        Text(item.plannedRr.map { String(format: "%.2fR", $0) } ?? "—")
                            .font(.system(size: 13.0, weight: .regular))
                            .monospacedDigit()
                            .foregroundStyle(palette.bull)
                            .lineLimit(1)
                        if let chg {
                            Text(String(format: "%+.1f%%", chg).replacingOccurrences(of: "-", with: "\u{2212}"))
                                .font(.system(size: 10.5, weight: .regular))
                                .monospacedDigit()
                                .foregroundStyle((chg >= 0 ? palette.bull : palette.bear).opacity(0.85))
                                .lineLimit(1)
                        }
                    }
                    .frame(width: 58, alignment: .trailing)

                    hoverTrashOverlay(hovered: hovered, fadeBase: fadeBase, height: 34, help: "从 12H 云带列表移除") {
                        store.dismissSignal(source: .cloud12H, id: item.id, symbol: item.symbol)
                    }
                }
                .frame(width: 58, alignment: .trailing)
            }
        }
        .id(item.id)
        .onTapGesture {
            store.selectCloudSignal(item)
        }
        .contextMenu {
            unifiedRowContextMenu(
                symbol: item.symbol,
                price: price,
                onOpenCurrent: { store.selectCloudSignal(item) },
                onOpenNewTab: {
                    store.openTab(symbol: item.symbol, period: .h12, focusTime: item.confirmedMs / 1000.0)
                },
                onRemoveFromList: {
                    store.dismissSignal(source: .cloud12H, id: item.id, symbol: item.symbol)
                }
            )
        }
    }

    func trendlineRow(_ item: TrendlineBreakItem) -> some View {
        let selected = (store.selectedEventId == item.eventId)
        let pct = item.computedChangePct ?? store.okxTickers[item.symbol]?.change24hPct
        let curP = store.rawQuotesSnapshot[item.symbol] ?? store.okxTickers[item.symbol]?.last ?? item.currentPrice ?? item.close
        let fadeBase: Color = selected ? palette.rowSelectedBg : palette.rowHoverBg

        return IsolatedHoverRow(selected: selected, palette: palette, height: 42) { hovered in
            HStack(spacing: 6) {
                flagRibbonCell(for: item.symbol, hovered: hovered, height: 42)

                CoinAvatarView(symbol: item.symbol, size: 20)

                VStack(alignment: .leading, spacing: 2.5) {
                    HStack(spacing: 4) {
                        Text(PriceFormatter.shortSymbol(item.symbol))
                            .font(.system(size: 13.0, weight: .regular))
                            .tracking(-0.15)
                            .foregroundStyle(palette.textPrimary)
                            .lineLimit(1)
                        let isTouch = (item.kind == "touch")
                        let kindTag: String = {
                            if isTouch {
                                return item.timeframe == "5m" ? "5m触" : "1H触"
                            }
                            return "1H破"
                        }()
                        let badgeTint = isTouch ? palette.warn : palette.bull
                        Text(kindTag)
                            .font(.system(size: 9.5, weight: isTouch ? .medium : .semibold))
                            .foregroundStyle(badgeTint)
                            .padding(.horizontal, 4.5)
                            .padding(.vertical, 1)
                            .background(badgeTint.opacity(palette.darkChrome ? 0.18 : 0.13))
                            .clipShape(RoundedRectangle(cornerRadius: 3.5, style: .continuous))
                            .fixedSize()
                        Spacer(minLength: 0)
                    }
                    Text(PriceFormatter.shanghaiShort(ms: item.confirmedMs))
                        .font(.system(size: 10.5, weight: .regular))
                        .monospacedDigit()
                        .foregroundStyle(palette.textMuted)
                        .lineLimit(1)
                }
                .layoutPriority(2)

                priceDiffText(symbol: item.symbol, price: curP, fontSize: 13.0)
                    .frame(width: 74, alignment: .trailing)

                ZStack(alignment: .trailing) {
                    changePctText(pct, showSign: false, fontSize: 13.0)
                        .frame(width: 58, alignment: .trailing)

                    hoverTrashOverlay(hovered: hovered, fadeBase: fadeBase, height: 34, help: "从趋势线列表移除") {
                        store.dismissSignal(source: .trendlineBreak, id: item.eventId, symbol: item.symbol)
                    }
                }
                .frame(width: 58, alignment: .trailing)
            }
        }
        .id(item.eventId)
        .onTapGesture {
            store.selectTrendlineBreak(item)
        }
        .contextMenu {
            unifiedRowContextMenu(
                symbol: item.symbol,
                price: curP,
                onOpenCurrent: { store.selectTrendlineBreak(item) },
                onOpenNewTab: {
                    store.openTab(symbol: item.symbol, period: .h1, focusTime: item.candleMs / 1000.0)
                },
                onRemoveFromList: {
                    store.dismissSignal(source: .trendlineBreak, id: item.eventId, symbol: item.symbol)
                }
            )
        }
    }

    /// 1:1 TradingView bottom active-symbol bar (22px icon + 13pt symbol + full-size flag + quick alert).
    var footerBar: some View {
        let sym = store.activeTab.symbol
        let flag = store.flagColor(for: sym)
        return HStack(spacing: 8) {
            CoinAvatarView(symbol: sym, size: 22)
            Text(PriceFormatter.tabSymbol(sym))
                .font(.system(size: 13.5, weight: .regular))
                .foregroundStyle(palette.textPrimary)
                .lineLimit(1)
            Spacer()
            Button {
                withAnimation(.easeOut(duration: 0.12)) {
                    store.toggleFlag(for: sym)
                }
            } label: {
                FlagRibbonShape()
                    .fill(flag.map { Color(hex: $0.hex) } ?? palette.textMuted.opacity(0.55))
                    .frame(width: 13, height: 14)
                    .frame(width: 26, height: 26)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .contextMenu { flagContextMenu(for: sym) }
            .fastTooltip(flag == nil ? "标记当前合约到标签列表 (⌥Return)" : "已加入\(flag!.title) (单击取消 · 右键换色)", edge: .top, darkChrome: palette.darkChrome)

            Button {
                let p = store.marketQuotes[sym] ?? store.activeTab.repo.livePrice ?? store.activeTab.repo.candles.last?.close
                withAnimation(.spring(response: 0.22, dampingFraction: 0.88)) {
                    store.openPriceAlertCreator(symbol: sym, price: p)
                }
            } label: {
                Image(systemName: "alarm")
                    .font(.system(size: 13.5, weight: .light))
                    .foregroundStyle(palette.textSecondary)
                    .frame(width: 26, height: 26)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .fastTooltip("为当前合约添加价格报警 (⌥A)", edge: .top, darkChrome: palette.darkChrome)
        }
        .padding(.horizontal, 12)
        .frame(height: 40)
        .overlay(alignment: .top) { Rectangle().fill(palette.hairline).frame(height: 1) }
    }


    // MARK: - Far-Right 44px Dock Strip (1:1 TradingView Minimal Line Icons)

    var dockStrip: some View {
        VStack(spacing: 8) {
            dockButton(tab: .signals, icon: "bookmark", badge: 0, tip: "Watchlist 与信号列表")
            dockButton(tab: .alarms, icon: "alarm", badge: store.unreadAlarmCount, tip: "报警中心：策略开关、勾叉条件与价格报警")
            dockButton(tab: .paper, icon: "square.stack.3d.up", badge: 0, tip: "模拟盘账户")
            dockButton(tab: .booklet, icon: "clock.arrow.circlepath", badge: 0, tip: "历史开仓回放")

            // Strategy Booklet modal button moved from TopToolbar to the right dock per user request
            Button {
                withAnimation(.spring(response: 0.22, dampingFraction: 0.88)) {
                    store.showBookletSheet.toggle()
                }
            } label: {
                Image(systemName: "book.closed")
                    .font(.system(size: 16, weight: .light))
                    .foregroundStyle(store.showBookletSheet ? palette.textPrimary : palette.textSecondary)
                    .frame(width: 34, height: 34)
                    .background(store.showBookletSheet ? palette.rowHoverBg : Color.clear)
                    .clipShape(RoundedRectangle(cornerRadius: 7))
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .fastTooltip("策略小册 (收益曲线与研究对照)", edge: .leading, darkChrome: palette.darkChrome)

            Spacer()

            // Personal notification settings (optional custom Bark / Telegram — defaults OFF to preserve host config)
            Button {
                withAnimation(.spring(response: 0.2, dampingFraction: 0.9)) {
                    store.showNotificationSettings = true
                }
            } label: {
                ZStack(alignment: .topTrailing) {
                    Image(systemName: "bell.and.waves.left.and.right")
                        .font(.system(size: 15, weight: .light))
                        .foregroundStyle(store.showNotificationSettings ? palette.textPrimary : palette.textSecondary)
                        .frame(width: 34, height: 34)
                        .background(store.showNotificationSettings ? palette.rowHoverBg : Color.clear)
                        .clipShape(RoundedRectangle(cornerRadius: 7))
                        .contentShape(Rectangle())
                    if store.notificationProfile.hasAnyCustomChannel {
                        Circle()
                            .fill(palette.bull)
                            .frame(width: 6, height: 6)
                            .offset(x: -5, y: 5)
                    }
                }
            }
            .buttonStyle(.plain)
            .fastTooltip("自定义通知配置 (Bark / Telegram)", edge: .leading, darkChrome: palette.darkChrome)

            Button {
                withAnimation(.snappy(duration: 0.24, extraBounce: 0.03)) {
                    store.rightSidebarVisible.toggle()
                }
            } label: {
                Image(systemName: store.rightSidebarVisible ? "sidebar.right" : "chevron.left.2")
                    .font(.system(size: 14, weight: .light))
                    .foregroundStyle(palette.textSecondary)
                    .frame(width: 32, height: 32)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .fastTooltip("收起 / 展开侧边栏 (⌘/)", edge: .leading, darkChrome: palette.darkChrome)
            .padding(.bottom, 8)
        }
        .padding(.top, 8)
        .frame(width: 44)
        .background(store.glassMode.isTranslucent ? Color.clear : palette.chromeBg)
    }

    func dockButton(tab: RightDockTab, icon: String, badge: Int, tip: String) -> some View {
        let active = (store.rightSidebarVisible && store.activeDockTab == tab)
        return Button {
            withAnimation(AppMotion.drawer) {
                if store.activeDockTab == tab && store.rightSidebarVisible {
                    store.rightSidebarVisible = false
                } else {
                    store.activeDockTab = tab
                    store.rightSidebarVisible = true
                    if tab == .alarms {
                        store.markTriggeredAlertsSeen()
                    }
                    if tab == .booklet {
                        Task { await store.loadBookletAndBacktest(track: store.selectedPaperTrack) }
                    }
                }
            }
        } label: {
            ZStack(alignment: .leading) {
                if active {
                    Capsule()
                        .fill(palette.accent)
                        .frame(width: 2.5, height: 18)
                        .offset(x: -3)
                        .matchedGeometryEffect(id: "dockActiveBar", in: dockNS)
                }

                ZStack(alignment: .topTrailing) {
                    Group {
                        if tab == .signals {
                            TVWatchlistBookmarkIcon(color: active ? palette.textPrimary : palette.textSecondary)
                                .frame(width: 20, height: 20)
                        } else {
                            Image(systemName: icon)
                                .font(.system(size: 16.5, weight: active ? .medium : .light))
                                .foregroundStyle(active ? palette.accent : palette.textSecondary)
                        }
                    }
                    .frame(width: 36, height: 36)
                    .background(active ? palette.controlActiveBg : Color.clear)
                    .overlay(
                        RoundedRectangle(cornerRadius: AppRadius.card, style: .continuous)
                            .stroke(active ? palette.accent.opacity(0.35) : Color.clear, lineWidth: 0.9)
                    )
                    .clipShape(RoundedRectangle(cornerRadius: AppRadius.card, style: .continuous))

                    if badge > 0 {
                        Text("\(min(badge, 99))")
                            .font(.system(size: 9, weight: .bold))
                            .monospacedDigit()
                            .contentTransition(.numericText())
                            .foregroundStyle(.white)
                            .padding(.horizontal, 4.5)
                            .padding(.vertical, 1)
                            .background(palette.bear)
                            .clipShape(Capsule())
                            .offset(x: 2, y: -2)
                    }
                }
            }
        }
        .buttonStyle(TactileButtonStyle(pressedScale: 0.94))
        .fastTooltip(tip, edge: .leading, darkChrome: palette.darkChrome)
    }
}

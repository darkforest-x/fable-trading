import AppKit
import SwiftUI

/// High-FPS (120Hz) AppKit `NSTableView` backing for Watchlist & Flagged Lists.
/// Reuses ~22 native `NSView` cells on screen regardless of list size (300+ symbols),
/// eliminates SwiftUI `LazyVStack` teardown/allocation jitter during fast inertial scrolling,
/// builds right-click `NSMenu` strictly on demand, and applies 10Hz WebSocket price ticks
/// in-place to visible rows without triggering SwiftUI layout or list re-sorting.
struct NativeWatchlistTableView: NSViewRepresentable {
    @Environment(\.appDensity) private var density

    @Environment(MarketRadarSession.self) private var radar: MarketRadarSession?
    let store: WorkspaceStore
    let symbols: [String]
    let selectedSymbol: String?
    let isFlaggedList: Bool
    let canDragReorder: Bool
    let canRemoveRow: Bool
    let palette: TerminalPalette
    let paletteSignature: String
    let quoteBatchToken: Int
    let flagToken: Int

    func makeCoordinator() -> Coordinator {
        Coordinator(store: store)
    }

    func makeNSView(context: Context) -> NSScrollView {
        let scrollView = NSScrollView()
        scrollView.drawsBackground = false
        scrollView.borderType = .noBorder
        scrollView.hasVerticalScroller = true
        scrollView.hasHorizontalScroller = false
        scrollView.autohidesScrollers = true
        scrollView.scrollerStyle = .overlay
        scrollView.automaticallyAdjustsContentInsets = false
        scrollView.contentInsets = NSEdgeInsets(top: 2, left: 0, bottom: 2, right: 0)

        let tableView = WatchlistAppKitTableView()
        tableView.headerView = nil
        tableView.backgroundColor = .clear
        tableView.gridStyleMask = []
        tableView.intercellSpacing = .zero
        tableView.rowHeight = density.watchlistRowHeight
        tableView.usesAutomaticRowHeights = false
        tableView.selectionHighlightStyle = .none
        tableView.focusRingType = .none
        tableView.style = .plain
        tableView.columnAutoresizingStyle = .uniformColumnAutoresizingStyle
        tableView.allowsEmptySelection = true
        tableView.allowsMultipleSelection = false
        tableView.registerForDraggedTypes([.string])
        tableView.setDraggingSourceOperationMask(.move, forLocal: true)

        let col = NSTableColumn(identifier: NSUserInterfaceItemIdentifier("WatchlistCol"))
        col.resizingMask = .autoresizingMask
        col.isEditable = false
        tableView.addTableColumn(col)

        let coord = context.coordinator
        coord.attach(tableView: tableView, scrollView: scrollView)
        tableView.dataSource = coord
        tableView.delegate = coord
        tableView.coordinator = coord

        scrollView.documentView = tableView
        return scrollView
    }

    func updateNSView(_ scrollView: NSScrollView, context: Context) {
        let canAnalyze = radar != nil && !store.activeTab.blocksMarketRadar && radar?.detail?.running != true
        let changed = context.coordinator.canAnalyze != canAnalyze
        context.coordinator.radar = radar
        context.coordinator.canAnalyze = canAnalyze
        context.coordinator.sync(
            store: store,
            symbols: symbols,
            selectedSymbol: selectedSymbol,
            isFlaggedList: isFlaggedList,
            canDragReorder: canDragReorder,
            canRemoveRow: canRemoveRow,
            palette: palette,
            paletteSignature: paletteSignature,
            quoteBatchToken: quoteBatchToken,
            flagToken: flagToken,
            density: density
        )
        if changed { context.coordinator.tableView?.reloadData() }
    }

    static func dismantleNSView(_ nsView: NSScrollView, coordinator: Coordinator) {
        coordinator.detach()
    }

    // MARK: - Cached Native Color Palette (Avoids Per-Row SwiftUI Color Bridging)

    struct NativeColors {
        let darkChrome: Bool
        let textPrimary: NSColor
        let textSecondary: NSColor
        let textMuted: NSColor
        let bull: NSColor
        let bear: NSColor
        let rowHoverBg: NSColor
        let rowSelectedBg: NSColor
        let hairline: NSColor
        let activeBorder: NSColor

        init(from palette: TerminalPalette) {
            self.darkChrome = palette.darkChrome
            self.textPrimary = NSColor(palette.textPrimary)
            self.textSecondary = NSColor(palette.textSecondary)
            self.textMuted = NSColor(palette.textMuted)
            self.bull = NSColor(palette.bull)
            self.bear = NSColor(palette.bear)
            self.rowHoverBg = NSColor(palette.rowHoverBg)
            self.rowSelectedBg = NSColor(palette.rowSelectedBg)
            self.hairline = NSColor(palette.hairline).withAlphaComponent(0.40)
            self.activeBorder = palette.darkChrome
                ? NSColor.white.withAlphaComponent(0.68)
                : NSColor.black.withAlphaComponent(0.84)
        }
    }

    // MARK: - Coordinator

    @MainActor
    final class Coordinator: NSObject, NSTableViewDataSource, NSTableViewDelegate {
        weak var store: WorkspaceStore?
        weak var radar: MarketRadarSession?
        var canAnalyze = false
        weak var tableView: WatchlistAppKitTableView?
        weak var scrollView: NSScrollView?

        var symbols: [String] = []
        var rowBySymbol: [String: Int] = [:]
        var selectedSymbol: String? = nil
        var isFlaggedList: Bool = false
        var canDragReorder: Bool = false
        var canRemoveRow: Bool = true
        var paletteSignature: String = ""
        var colors: NativeColors = NativeColors(from: TerminalPalette.resolve(.tvClassic, systemScheme: .dark))
        var lastQuoteBatchToken: Int = -1
        var lastFlagToken: Int = -1
        var density: AppDensity = .standard
        var hoveredRow: Int = -1
        var isLiveScrolling: Bool = false

        private var iconObserver: NSObjectProtocol?
        private var liveScrollStartObs: NSObjectProtocol?
        private var liveScrollEndObs: NSObjectProtocol?

        static let cellId = NSUserInterfaceItemIdentifier("WatchlistCell")
        static let dragPasteboardType = NSPasteboard.PasteboardType.string

        init(store: WorkspaceStore) {
            self.store = store
            super.init()
        }

        func attach(tableView: WatchlistAppKitTableView, scrollView: NSScrollView) {
            self.tableView = tableView
            self.scrollView = scrollView

            store?.onLiveQuoteTick = { [weak self] sym in
                self?.handleLiveQuoteTick(symbol: sym)
            }

            let nc = NotificationCenter.default
            iconObserver = nc.addObserver(forName: .coinIconDidDecode, object: nil, queue: .main) { [weak self] note in
                let decodedBase = note.object as? String
                MainActor.assumeIsolated {
                    self?.refreshVisibleIcons(matchingBase: decodedBase)
                }
            }
            liveScrollStartObs = nc.addObserver(forName: NSScrollView.willStartLiveScrollNotification, object: scrollView, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated {
                    self?.isLiveScrolling = true
                    self?.setHoveredRow(-1)
                }
            }
            liveScrollEndObs = nc.addObserver(forName: NSScrollView.didEndLiveScrollNotification, object: scrollView, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated {
                    self?.isLiveScrolling = false
                }
            }
        }

        func detach() {
            if let obs = iconObserver { NotificationCenter.default.removeObserver(obs) }
            if let obs = liveScrollStartObs { NotificationCenter.default.removeObserver(obs) }
            if let obs = liveScrollEndObs { NotificationCenter.default.removeObserver(obs) }
            iconObserver = nil
            liveScrollStartObs = nil
            liveScrollEndObs = nil
            store?.onLiveQuoteTick = nil
        }

        func sync(
            store: WorkspaceStore,
            symbols: [String],
            selectedSymbol: String?,
            isFlaggedList: Bool,
            canDragReorder: Bool,
            canRemoveRow: Bool,
            palette: TerminalPalette,
            paletteSignature: String,
            quoteBatchToken: Int,
            flagToken: Int,
            density: AppDensity
        ) {
            self.store = store
            if store.onLiveQuoteTick == nil {
                store.onLiveQuoteTick = { [weak self] sym in
                    self?.handleLiveQuoteTick(symbol: sym)
                }
            }
            let listChanged = (self.symbols != symbols) || (self.isFlaggedList != isFlaggedList)
            let paletteChanged = (self.paletteSignature != paletteSignature)
            let prevSelected = self.selectedSymbol
            let selectionChanged = (prevSelected != selectedSymbol)
            let quoteBatchChanged = (self.lastQuoteBatchToken != quoteBatchToken)
            let flagChanged = (self.lastFlagToken != flagToken)
            let densityChanged = (self.density != density)

            self.isFlaggedList = isFlaggedList
            self.canDragReorder = canDragReorder
            self.canRemoveRow = canRemoveRow
            self.selectedSymbol = selectedSymbol
            self.lastQuoteBatchToken = quoteBatchToken
            self.lastFlagToken = flagToken
            self.density = density

            if paletteChanged {
                self.paletteSignature = paletteSignature
                self.colors = NativeColors(from: palette)
            }

            guard let tv = tableView else { return }

            if densityChanged {
                tv.rowHeight = density.watchlistRowHeight
            }

            if listChanged {
                self.symbols = symbols
                var idxMap: [String: Int] = [:]
                idxMap.reserveCapacity(symbols.count)
                for (i, s) in symbols.enumerated() { idxMap[s] = i }
                self.rowBySymbol = idxMap
                self.hoveredRow = -1
                tv.reloadData()
                return
            }

            if densityChanged {
                if !symbols.isEmpty {
                    tv.noteHeightOfRows(withIndexesChanged: IndexSet(integersIn: 0..<symbols.count))
                }
                refreshVisibleRows(full: true)
                return
            }

            if paletteChanged {
                refreshVisibleRows(full: true)
                return
            }

            if selectionChanged {
                if let old = prevSelected, let r = rowBySymbol[old] {
                    refreshRowIfVisible(r)
                }
                if let next = selectedSymbol, let r = rowBySymbol[next] {
                    refreshRowIfVisible(r)
                    let vis = tv.rows(in: tv.visibleRect)
                    if !NSLocationInRange(r, vis) {
                        tv.scrollRowToVisible(r)
                    }
                }
            }

            if flagChanged {
                refreshVisibleRows(full: true)
            } else if quoteBatchChanged {
                refreshVisibleRows(full: false)
            }
        }

        // MARK: - In-Place Visible Row Updates (Zero Reload, Zero Scroll Interruption)

        private func handleLiveQuoteTick(symbol: String) {
            guard let tv = tableView, let row = rowBySymbol[symbol] else { return }
            let visibleRange = tv.rows(in: tv.visibleRect)
            guard NSLocationInRange(row, visibleRange),
                  let cell = tv.view(atColumn: 0, row: row, makeIfNecessary: false) as? WatchlistRowCellView,
                  let store else { return }
            let ticker = store.okxTickers[symbol]
            let price = store.watchlistPrice(for: symbol)
            let diff = store.rawPriceTickDiffs[symbol]
            cell.updatePriceOnly(price: price, diff: diff, changePct: ticker?.change24hPct, colors: colors)
        }

        private func refreshVisibleRows(full: Bool) {
            guard let tv = tableView, let store else { return }
            let range = tv.rows(in: tv.visibleRect)
            guard range.length > 0 else { return }
            let end = min(symbols.count, range.location + range.length)
            for row in range.location..<end {
                guard let cell = tv.view(atColumn: 0, row: row, makeIfNecessary: false) as? WatchlistRowCellView else { continue }
                let sym = symbols[row]
                if full {
                    configureCell(cell, row: row, symbol: sym, store: store)
                } else {
                    let ticker = store.okxTickers[sym]
                    let price = store.watchlistPrice(for: sym)
                    let diff = store.rawPriceTickDiffs[sym]
                    cell.updatePriceOnly(price: price, diff: diff, changePct: ticker?.change24hPct, colors: colors)
                }
            }
        }

        private func refreshRowIfVisible(_ row: Int) {
            guard let tv = tableView, let store, row >= 0, row < symbols.count else { return }
            let range = tv.rows(in: tv.visibleRect)
            guard NSLocationInRange(row, range),
                  let cell = tv.view(atColumn: 0, row: row, makeIfNecessary: false) as? WatchlistRowCellView else { return }
            configureCell(cell, row: row, symbol: symbols[row], store: store)
        }

        private func refreshVisibleIcons(matchingBase: String?) {
            guard let tv = tableView else { return }
            let range = tv.rows(in: tv.visibleRect)
            guard range.length > 0 else { return }
            let end = min(symbols.count, range.location + range.length)
            for row in range.location..<end {
                let sym = symbols[row]
                if let base = matchingBase, PriceFormatter.shortSymbol(sym).lowercased() != base {
                    continue
                }
                if let cell = tv.view(atColumn: 0, row: row, makeIfNecessary: false) as? WatchlistRowCellView {
                    cell.iconView.image = CoinIconProvider.shared.cachedRoundedIcon(for: sym)
                }
            }
        }

        func setHoveredRow(_ nextRow: Int) {
            let clamped = (nextRow >= 0 && nextRow < symbols.count && !isLiveScrolling) ? nextRow : -1
            guard clamped != hoveredRow else { return }
            let prev = hoveredRow
            hoveredRow = clamped
            if prev >= 0 { refreshRowIfVisible(prev) }
            if clamped >= 0 { refreshRowIfVisible(clamped) }
        }

        func configureCell(_ cell: WatchlistRowCellView, row: Int, symbol: String, store: WorkspaceStore) {
            let selected = (selectedSymbol == symbol)
            let hovered = (hoveredRow == row)
            let ticker = store.okxTickers[symbol]
            let price = store.watchlistPrice(for: symbol)
            let diff = store.rawPriceTickDiffs[symbol]
            let flagColor = store.flagColor(for: symbol)

            cell.bindAnalysis(symbol: symbol, enabled: canAnalyze, dark: colors.darkChrome, emphasized: selected || hovered) { [weak self] in
                guard let self, self.canAnalyze, let store = self.store else { return }
                self.radar?.previewSymbol(symbol, store: store)
            }
            cell.configure(
                symbol: symbol,
                selected: selected,
                hovered: hovered,
                canRemove: canRemoveRow,
                flagColor: flagColor,
                price: price,
                diff: diff,
                changePct: ticker?.change24hPct,
                colors: colors,
                density: density,
                onToggleFlag: { [weak self] in
                    guard let self, let store = self.store else { return }
                    store.toggleFlag(for: symbol)
                },
                onRemove: { [weak self] in
                    guard let self, let store = self.store else { return }
                    if self.isFlaggedList {
                        store.setFlag(nil, for: symbol)
                    } else {
                        store.removeFromWatchlist(symbol)
                    }
                }
            )
        }

        // MARK: - NSTableViewDataSource & Delegate

        func numberOfRows(in tableView: NSTableView) -> Int {
            symbols.count
        }

        func tableView(_ tableView: NSTableView, viewFor tableColumn: NSTableColumn?, row: Int) -> NSView? {
            guard row >= 0, row < symbols.count, let store else { return nil }
            let cell = (tableView.makeView(withIdentifier: Self.cellId, owner: self) as? WatchlistRowCellView)
                ?? WatchlistRowCellView(identifier: Self.cellId)
            configureCell(cell, row: row, symbol: symbols[row], store: store)
            return cell
        }

        func tableView(_ tableView: NSTableView, shouldSelectRow row: Int) -> Bool {
            false
        }

        func handleRowClick(row: Int) {
            guard row >= 0, row < symbols.count, let store else { return }
            store.activeTab.setSymbol(symbols[row])
        }

        // MARK: - Native Drag Reordering (Active Only in Custom Sort Mode)

        func tableView(_ tableView: NSTableView, pasteboardWriterForRow row: Int) -> NSPasteboardWriting? {
            guard canDragReorder, row >= 0, row < symbols.count else { return nil }
            let item = NSPasteboardItem()
            item.setString(symbols[row], forType: Self.dragPasteboardType)
            return item
        }

        func tableView(
            _ tableView: NSTableView,
            validateDrop info: NSDraggingInfo,
            proposedRow row: Int,
            proposedDropOperation dropOperation: NSTableView.DropOperation
        ) -> NSDragOperation {
            guard canDragReorder else { return [] }
            if dropOperation == .on {
                tableView.setDropRow(row, dropOperation: .above)
            }
            return .move
        }

        func tableView(
            _ tableView: NSTableView,
            acceptDrop info: NSDraggingInfo,
            row: Int,
            dropOperation: NSTableView.DropOperation
        ) -> Bool {
            guard canDragReorder,
                  let store,
                  let src = info.draggingPasteboard.string(forType: Self.dragPasteboardType),
                  !symbols.isEmpty else { return false }
            let targetIdx = min(max(0, row), symbols.count - 1)
            let targetSym = symbols[targetIdx]
            guard src != targetSym else { return false }
            store.moveWatchlistSymbol(src, before: targetSym)
            return true
        }

        // MARK: - On-Demand Right-Click NSMenu (Zero Upfront Per-Row Allocation!)

        func buildContextMenu(forRow row: Int) -> NSMenu? {
            guard row >= 0, row < symbols.count, let store else { return nil }
            let symbol = symbols[row]
            let price = store.watchlistPrice(for: symbol)
            let menu = NSMenu()
            menu.autoenablesItems = false

            func addItem(_ title: String, action: @escaping () -> Void) -> NSMenuItem {
                let item = ActionMenuItem(title: title, handler: action)
                menu.addItem(item)
                return item
            }

            _ = addItem("在当前标签页看图") { store.activeTab.setSymbol(symbol) }
            _ = addItem("在新标签页打开") { store.openTab(symbol: symbol, period: store.activeTab.period) }
            menu.addItem(.separator())

            // Flag submenu (5 colors + clear)
            let curFlag = store.flagColor(for: symbol)
            let flagSub = NSMenu()
            for c in SymbolFlagColor.allCases {
                let fi = ActionMenuItem(title: c.title) { store.setFlag(c, for: symbol) }
                if curFlag == c { fi.state = .on }
                flagSub.addItem(fi)
            }
            if curFlag != nil {
                flagSub.addItem(.separator())
                flagSub.addItem(ActionMenuItem(title: "取消标签") { store.setFlag(nil, for: symbol) })
            }
            let flagRoot = NSMenuItem(title: curFlag == nil ? "标记标签" : "更改标签 (\(curFlag!.title))", action: nil, keyEquivalent: "")
            flagRoot.submenu = flagSub
            menu.addItem(flagRoot)

            // Custom watchlists submenu
            let listSub = NSMenu()
            for list in store.customWatchlists {
                let included = list.symbols.contains(symbol.uppercased())
                let li = ActionMenuItem(title: list.name) { store.addSymbol(symbol, toCustomList: list.id) }
                if included { li.state = .on }
                listSub.addItem(li)
            }
            if !store.customWatchlists.isEmpty { listSub.addItem(.separator()) }
            listSub.addItem(ActionMenuItem(title: "创建新列表…") {
                store.renamingCustomListId = nil
                store.showCreateListModal = true
            })
            let listRoot = NSMenuItem(title: "添加到我的列表", action: nil, keyEquivalent: "")
            listRoot.submenu = listSub
            menu.addItem(listRoot)

            _ = addItem("添加价格报警…") { store.openPriceAlertCreator(symbol: symbol, price: price, mode: .price) }
            _ = addItem("添加条件报警（勾叉 ✓× / 趋势线）…") { store.openPriceAlertCreator(symbol: symbol, price: price, mode: .condition) }

            let fhStatus = store.fullHistoryStatus(for: symbol)
            let fhLabel: String = {
                if let fhStatus, fhStatus.isReady { return "✓ 全历史已离线（点击增量同步）" }
                if let fhStatus, fhStatus.isSyncing { return "↻ 全历史离线同步中 (\(Int(fhStatus.progressPct.rounded()))%)" }
                return "离线下载全历史 K 线"
            }()
            _ = addItem(fhLabel) {
                Task { await store.requestOfflineFullHistory(symbol: symbol) }
            }

            _ = addItem("复制合约名 (\(PriceFormatter.tabSymbol(symbol)))") {
                let pb = NSPasteboard.general
                pb.clearContents()
                pb.setString(PriceFormatter.tabSymbol(symbol), forType: .string)
                store.showToast("已复制 \(PriceFormatter.tabSymbol(symbol))")
            }

            menu.addItem(.separator())
            if !isFlaggedList {
                _ = addItem("置顶到 Watchlist 最前") { store.pinWatchlistSymbol(symbol) }
                _ = addItem("上移一位") { store.moveWatchlistSymbol(symbol, by: -1) }
                _ = addItem("下移一位") { store.moveWatchlistSymbol(symbol, by: 1) }
                menu.addItem(.separator())
                _ = addItem("从 Watchlist 隐藏") { store.removeFromWatchlist(symbol) }
            } else {
                _ = addItem("置顶到 Watchlist 最前") { store.pinWatchlistSymbol(symbol) }
                _ = addItem("移出标签列表") { store.setFlag(nil, for: symbol) }
            }

            return menu
        }
    }
}

// MARK: - Single Table-Level Hover Tracking + On-Demand Context Menu + Clean Row Click

final class WatchlistAppKitTableView: NSTableView {
    weak var coordinator: NativeWatchlistTableView.Coordinator?
    private var hoverTrackingArea: NSTrackingArea?

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if let existing = hoverTrackingArea {
            removeTrackingArea(existing)
        }
        let area = NSTrackingArea(
            rect: .zero,
            options: [.mouseMoved, .mouseEnteredAndExited, .activeInKeyWindow, .inVisibleRect],
            owner: self,
            userInfo: nil
        )
        addTrackingArea(area)
        hoverTrackingArea = area
    }

    override func mouseMoved(with event: NSEvent) {
        let pt = convert(event.locationInWindow, from: nil)
        let row = self.row(at: pt)
        coordinator?.setHoveredRow(row)
    }

    override func mouseExited(with event: NSEvent) {
        coordinator?.setHoveredRow(-1)
    }

    override func mouseDown(with event: NSEvent) {
        let pt = convert(event.locationInWindow, from: nil)
        let r = row(at: pt)
        if r >= 0, let cell = view(atColumn: 0, row: r, makeIfNecessary: false) as? WatchlistRowCellView {
            let cellPt = cell.convert(event.locationInWindow, from: nil)
            if cell.analysisButton.frame.contains(cellPt) {
                cell.triggerAnalysis()
                return
            }
            if cell.flagHitArea.frame.contains(cellPt) {
                cell.triggerFlagTap()
                return
            }
            if !cell.removeButton.isHidden && cell.removeButton.frame.contains(cellPt) {
                cell.triggerRemoveTap()
                return
            }
        }
        super.mouseDown(with: event)
        if r >= 0 && event.clickCount >= 1 {
            let endPt = convert(window?.mouseLocationOutsideOfEventStream ?? event.locationInWindow, from: nil)
            if hypot(endPt.x - pt.x, endPt.y - pt.y) < 5.0 {
                coordinator?.handleRowClick(row: r)
            }
        }
    }

    override func menu(for event: NSEvent) -> NSMenu? {
        let pt = convert(event.locationInWindow, from: nil)
        let r = row(at: pt)
        guard r >= 0 else { return nil }
        return coordinator?.buildContextMenu(forRow: r)
    }
}

// MARK: - Reusable Zero-Allocation Native Watchlist Cell View

/// Keep the SwiftUI headings aligned with the native row's trailing edges.
struct WatchlistQuoteColumns {
    let compact: Bool
    let price: CGFloat
    let change: CGFloat
    let gap: CGFloat
    let inset: CGFloat

    init(width: CGFloat) {
        compact = width < 306
        price = compact ? 69 : 74
        change = compact ? 55 : 58
        gap = compact ? 3 : 6
        inset = compact ? 8 : 10
    }
}

final class WatchlistRowCellView: NSTableCellView {
    private var density: AppDensity = .standard
    private var symbolFont: NSFont { NSFont.systemFont(ofSize: density.primaryFontSize, weight: .regular) }
    private var quoteFont: NSFont { NSFont.monospacedDigitSystemFont(ofSize: density.primaryFontSize, weight: .regular) }
    private static let priceStyle: NSParagraphStyle = {
        let style = NSMutableParagraphStyle()
        style.alignment = .right
        style.lineBreakMode = .byClipping
        return style
    }()
    private var fullSymbol = ""
    private var baseSymbol = ""
    private var symbolOptions: [(title: String, font: NSFont, width: CGFloat)] = []

    private let bgLayer = CALayer()
    private let hairlineLayer = CALayer()
    private let fadeLayer = CAGradientLayer()

    let flagHitArea = FlagRibbonNativeView()
    let iconView = NSImageView()
    private let symbolLabel = NSTextField(labelWithString: "")
    private let priceLabel = NSTextField(labelWithString: "")
    private let changeLabel = NSTextField(labelWithString: "")
    let removeButton = NSButton()
    // Stitch b429b82044bf4daa93b7c32c4d2b1c68, PNG 13067556e9b8466a9f93d31258103fcc, HTML 0522490a09bb4ee5812f438413fe6701.
    let analysisButton = NSButton()
    private var onAnalysis: (() -> Void)?

    func bindAnalysis(symbol: String, enabled: Bool, dark: Bool, emphasized: Bool, action: @escaping () -> Void) {
        onAnalysis = action
        analysisButton.isEnabled = enabled
        let title = "\(PriceFormatter.shortSymbol(symbol)) · AI 分析"
        analysisButton.setAccessibilityLabel(title)
        analysisButton.toolTip = enabled ? title + "（先本地预览）" : "回放或单币复核期间不可用"
        let tint = dark ? NSColor.systemCyan : NSColor.systemBlue
        analysisButton.contentTintColor = tint.withAlphaComponent(emphasized ? 1 : 0.78)
    }

    @objc func triggerAnalysis() {
        if analysisButton.isEnabled { onAnalysis?() }
    }

    private var onToggleFlag: (() -> Void)?
    private var onRemove: (() -> Void)?
    private var isSelectedRow = false
    private var isHoveredRow = false
    private var lastPriceFormatted: String = ""
    private var lastDiffPrefixLen: Int = -1
    private var lastDiffDir: Int = 0

    init(identifier: NSUserInterfaceItemIdentifier) {
        super.init(frame: NSRect(x: 0, y: 0, width: 280, height: 34))
        self.identifier = identifier
        self.wantsLayer = true
        self.layerContentsRedrawPolicy = .onSetNeedsDisplay
        setupSublayersAndSubviews()
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError() }

    private func setupSublayersAndSubviews() {
        bgLayer.cornerRadius = 6
        bgLayer.cornerCurve = .continuous
        bgLayer.actions = ["backgroundColor": NSNull(), "borderColor": NSNull(), "borderWidth": NSNull(), "bounds": NSNull(), "position": NSNull()]
        layer?.addSublayer(bgLayer)

        hairlineLayer.actions = ["backgroundColor": NSNull(), "hidden": NSNull(), "bounds": NSNull(), "position": NSNull()]
        layer?.addSublayer(hairlineLayer)

        iconView.imageScaling = .scaleAxesIndependently
        iconView.wantsLayer = false

        symbolLabel.font = symbolFont
        symbolLabel.lineBreakMode = .byTruncatingTail
        symbolLabel.maximumNumberOfLines = 1
        symbolLabel.isBordered = false
        symbolLabel.drawsBackground = false

        priceLabel.font = quoteFont
        priceLabel.alignment = .right
        priceLabel.lineBreakMode = .byClipping
        priceLabel.maximumNumberOfLines = 1
        priceLabel.isBordered = false
        priceLabel.drawsBackground = false
        priceLabel.allowsDefaultTighteningForTruncation = true

        changeLabel.font = quoteFont
        changeLabel.alignment = .right
        changeLabel.lineBreakMode = .byClipping
        changeLabel.maximumNumberOfLines = 1
        changeLabel.isBordered = false
        changeLabel.drawsBackground = false
        changeLabel.allowsDefaultTighteningForTruncation = true

        removeButton.isBordered = false
        removeButton.bezelStyle = .inline
        removeButton.title = ""
        removeButton.image = NSImage(systemSymbolName: "trash", accessibilityDescription: "移除")
        removeButton.imagePosition = .imageOnly
        removeButton.symbolConfiguration = NSImage.SymbolConfiguration(pointSize: 12.5, weight: .light)
        removeButton.isHidden = true
        removeButton.target = self
        removeButton.action = #selector(handleRemoveClick)

        analysisButton.title = ""
        analysisButton.isBordered = false
        analysisButton.image = NSImage(systemSymbolName: "sparkles", accessibilityDescription: "AI 分析")
        analysisButton.imagePosition = .imageOnly
        analysisButton.symbolConfiguration = NSImage.SymbolConfiguration(pointSize: 12, weight: .medium)
        analysisButton.target = self
        analysisButton.action = #selector(triggerAnalysis)
        addSubview(analysisButton)
        addSubview(flagHitArea)
        addSubview(iconView)
        addSubview(symbolLabel)
        addSubview(priceLabel)
        addSubview(changeLabel)

        fadeLayer.startPoint = CGPoint(x: 0, y: 0.5)
        fadeLayer.endPoint = CGPoint(x: 1, y: 0.5)
        fadeLayer.isHidden = true
        fadeLayer.actions = ["colors": NSNull(), "hidden": NSNull(), "bounds": NSNull(), "position": NSNull()]
        layer?.addSublayer(fadeLayer)

        addSubview(removeButton)
    }

    override func layout() {
        super.layout()
        let w = bounds.width
        let h = bounds.height

        bgLayer.frame = CGRect(x: 2, y: 0, width: max(0, w - 4), height: h)
        hairlineLayer.frame = CGRect(x: 10, y: 0, width: max(0, w - 20), height: 1)

        // Left: 2pt outer pad + 3pt inner pad = 5pt
        let flagX: CGFloat = 5
        flagHitArea.frame = CGRect(x: flagX, y: 0, width: 14, height: h)

        analysisButton.frame = CGRect(x: flagHitArea.frame.maxX + 2, y: floor((h - 21) / 2), width: 21, height: 21)
        let columns = WatchlistQuoteColumns(width: w)
        let iconX = analysisButton.frame.maxX + (columns.compact ? 2 : 5)
        let iconSize: CGFloat = columns.compact ? 18 : 20
        iconView.frame = CGRect(x: iconX, y: floor((h - iconSize) / 2), width: iconSize, height: iconSize)

        let rightEdge = w - columns.inset
        let changeX = rightEdge - columns.change
        let current = priceLabel.attributedStringValue
        if current.length > 0 {
            let font = fittedQuoteFont(current.string, width: columns.price)
            if current.attribute(.font, at: 0, effectiveRange: nil) as? NSFont != font {
                let scaled = NSMutableAttributedString(attributedString: current)
                scaled.addAttribute(.font, value: font, range: NSRange(location: 0, length: scaled.length))
                priceLabel.attributedStringValue = scaled
            }
        }

        // Anchor the quote on its right edge and give unused leading space back to the name.
        let priceWidth = displayedPriceWidth(columns)
        let priceX = changeX - columns.gap - priceWidth
        let symX = iconView.frame.maxX + 4
        let symW = max(0, priceX - columns.gap - symX)

        let textHeight = density.primaryFontSize + 4
        symbolLabel.frame = CGRect(x: symX, y: floor((h - textHeight) * 0.5), width: symW, height: textHeight)
        priceLabel.frame = CGRect(x: priceX, y: floor((h - textHeight) * 0.5), width: priceWidth, height: textHeight)
        changeLabel.frame = CGRect(x: changeX, y: floor((h - textHeight) * 0.5), width: columns.change, height: textHeight)

        updateSymbolLabel()
        let changeFont = fittedQuoteFont(changeLabel.stringValue, width: columns.change)
        if changeLabel.font != changeFont { changeLabel.font = changeFont }

        fadeLayer.frame = CGRect(x: rightEdge - 48, y: 3, width: 24, height: h - 6)
        removeButton.frame = CGRect(x: rightEdge - 24, y: 3, width: 24, height: h - 6)
    }

    func configure(
        symbol: String,
        selected: Bool,
        hovered: Bool,
        canRemove: Bool,
        flagColor: SymbolFlagColor?,
        price: Double?,
        diff: PriceTickDiff?,
        changePct: Double?,
        colors: NativeWatchlistTableView.NativeColors,
        density: AppDensity,
        onToggleFlag: @escaping () -> Void,
        onRemove: @escaping () -> Void
    ) {
        let densityChanged = self.density != density
        self.density = density
        self.isSelectedRow = selected
        self.isHoveredRow = hovered
        self.onToggleFlag = onToggleFlag
        self.onRemove = onRemove

        // Row chrome
        if selected {
            bgLayer.backgroundColor = colors.rowSelectedBg.cgColor
            bgLayer.borderColor = colors.activeBorder.cgColor
            bgLayer.borderWidth = colors.darkChrome ? 1.25 : 1.35
            hairlineLayer.isHidden = true
        } else if hovered {
            bgLayer.backgroundColor = colors.rowHoverBg.cgColor
            bgLayer.borderColor = NSColor.clear.cgColor
            bgLayer.borderWidth = 0
            hairlineLayer.isHidden = false
            hairlineLayer.backgroundColor = colors.hairline.cgColor
        } else {
            bgLayer.backgroundColor = NSColor.clear.cgColor
            bgLayer.borderColor = NSColor.clear.cgColor
            bgLayer.borderWidth = 0
            hairlineLayer.isHidden = false
            hairlineLayer.backgroundColor = colors.hairline.cgColor
        }

        // Flag ribbon
        if let flagColor {
            flagHitArea.ribbonColor = Self.nsColor(hex: flagColor.hex)
        } else if hovered {
            flagHitArea.ribbonColor = colors.textMuted.withAlphaComponent(0.68)
        } else {
            flagHitArea.ribbonColor = .clear
        }

        // Pre-rendered 40x40px circular icon (zero disk I/O, zero GPU clip)
        iconView.image = CoinIconProvider.shared.cachedRoundedIcon(for: symbol)

        // Measure only on symbol or density changes, never on every market tick.
        let tabSym = PriceFormatter.tabSymbol(symbol)
        if densityChanged || fullSymbol != tabSym {
            fullSymbol = tabSym
            baseSymbol = PriceFormatter.shortSymbol(symbol)
            symbolLabel.toolTip = tabSym
            let size = density.primaryFontSize
            var fonts = [
                symbolFont,
                NSFont.systemFont(ofSize: size, weight: .regular, width: .init(rawValue: -0.11)),
                NSFont.systemFont(ofSize: size, weight: .regular, width: .condensed)
            ]
            if size > 12 { fonts.append(.systemFont(ofSize: 12, weight: .regular, width: .condensed)) }
            symbolOptions = [fullSymbol, baseSymbol].flatMap { title in
                fonts.map { font in
                    (title, font, ceil((title as NSString).size(withAttributes: [.font: font]).width) + 4)
                }
            }
            needsLayout = true
        }
        symbolLabel.textColor = colors.textPrimary

        // Live price + 24h change%
        lastPriceFormatted = ""
        updatePriceOnly(price: price, diff: diff, changePct: changePct, colors: colors)

        // Hover delete overlay
        let showTrash = hovered && canRemove
        removeButton.isHidden = !showTrash
        fadeLayer.isHidden = !showTrash
        if showTrash {
            let fadeBase = selected ? colors.rowSelectedBg : colors.rowHoverBg
            fadeLayer.colors = [
                fadeBase.withAlphaComponent(0.0).cgColor,
                fadeBase.withAlphaComponent(0.95).cgColor,
                fadeBase.cgColor,
            ]
            removeButton.contentTintColor = colors.textSecondary
            removeButton.wantsLayer = true
            removeButton.layer?.backgroundColor = fadeBase.cgColor
        }
    }

    private func displayedPriceWidth(_ columns: WatchlistQuoteColumns) -> CGFloat {
        if lastPriceFormatted.isEmpty || lastPriceFormatted == "—" { return columns.price }
        return min(columns.price, ceil(priceLabel.fittingSize.width))
    }

    private func updateSymbolLabel() {
        let width = symbolLabel.frame.width
        guard width > 0, !baseSymbol.isEmpty else { return }
        let title: String
        let font: NSFont
        if let option = symbolOptions.first(where: { $0.width <= width }) {
            (title, font) = (option.title, option.font)
        } else {
            title = baseSymbol
            let compact = NSFont.systemFont(ofSize: density.primaryFontSize, weight: .regular, width: .compressed)
            let size = fittedSize(title, font: compact, width: width)
            font = NSFont.systemFont(ofSize: size, weight: .regular, width: .compressed)
        }
        if symbolLabel.font != font { symbolLabel.font = font }
        if symbolLabel.stringValue != title { symbolLabel.stringValue = title }
    }

    private func fittedSize(_ text: String, font: NSFont, width: CGFloat) -> CGFloat {
        let available = width - 4
        guard available > 0, !text.isEmpty else { return font.pointSize }
        let natural = (text as NSString).size(withAttributes: [.font: font]).width
        guard natural > available else { return font.pointSize }
        return max(10, floor(font.pointSize * available / natural * 2) / 2)
    }

    private func fittedQuoteFont(_ text: String, width: CGFloat) -> NSFont {
        var size = fittedSize(text, font: quoteFont, width: width)
        guard size < density.primaryFontSize else { return quoteFont }
        // Optical sizing can leave the proportional estimate a fraction of a point too wide.
        var font = NSFont.monospacedDigitSystemFont(ofSize: size, weight: .regular)
        while size > 10 && (text as NSString).size(withAttributes: [.font: font]).width > width - 4 {
            size -= 0.5
            font = NSFont.monospacedDigitSystemFont(ofSize: size, weight: .regular)
        }
        return font
    }

    func updatePriceOnly(
        price: Double?,
        diff: PriceTickDiff?,
        changePct: Double?,
        colors: NativeWatchlistTableView.NativeColors
    ) {
        let formatted = PriceFormatter.format(price)
        let split = PriceFormatter.diffSplit(previous: diff?.previousText, current: formatted)
        let dir = (!split.changed.isEmpty ? (diff?.direction ?? 0) : 0)

        if formatted != lastPriceFormatted || split.prefix.count != lastDiffPrefixLen || dir != lastDiffDir {
            lastPriceFormatted = formatted
            lastDiffPrefixLen = split.prefix.count
            lastDiffDir = dir

            let columns = WatchlistQuoteColumns(width: bounds.width)
            let value = NSMutableAttributedString(string: formatted, attributes: [
                .font: fittedQuoteFont(formatted, width: columns.price),
                .paragraphStyle: Self.priceStyle,
                .foregroundColor: colors.textPrimary,
            ])
            if dir != 0 {
                let changed = NSRange(location: split.prefix.utf16.count, length: split.changed.utf16.count)
                value.addAttribute(.foregroundColor, value: dir > 0 ? colors.bull : colors.bear, range: changed)
            }
            priceLabel.attributedStringValue = value
            if displayedPriceWidth(columns) != priceLabel.frame.width { needsLayout = true }
        }

        let change = changePct.map { String(format: "%.2f%%", $0).replacingOccurrences(of: "-", with: "\u{2212}") } ?? "—"
        if changeLabel.stringValue != change {
            changeLabel.stringValue = change
            changeLabel.font = fittedQuoteFont(change, width: changeLabel.bounds.width)
        }
        changeLabel.textColor = changePct.map { $0 >= 0 ? colors.bull : colors.bear } ?? colors.textMuted
    }

    func triggerFlagTap() {
        onToggleFlag?()
    }

    func triggerRemoveTap() {
        onRemove?()
    }

    @objc private func handleRemoveClick() {
        onRemove?()
    }

    private static func nsColor(hex: UInt32) -> NSColor {
        NSColor(
            srgbRed: CGFloat((hex >> 16) & 0xFF) / 255.0,
            green: CGFloat((hex >> 8) & 0xFF) / 255.0,
            blue: CGFloat(hex & 0xFF) / 255.0,
            alpha: 1.0
        )
    }
}

/// Lightweight custom AppKit view rendering TradingView's 11x12 swallowtail flag ribbon.
final class FlagRibbonNativeView: NSView {
    var ribbonColor: NSColor = .clear {
        didSet {
            if ribbonColor != oldValue { needsDisplay = true }
        }
    }

    override var isFlipped: Bool { true }

    override func draw(_ dirtyRect: NSRect) {
        guard ribbonColor.alphaComponent > 0.01, let ctx = NSGraphicsContext.current?.cgContext else { return }
        let rw: CGFloat = 11
        let rh: CGFloat = 12
        let ox: CGFloat = 0
        let oy: CGFloat = floor((bounds.height - rh) * 0.5)

        ctx.setFillColor(ribbonColor.cgColor)
        ctx.beginPath()
        ctx.move(to: CGPoint(x: ox, y: oy))
        ctx.addLine(to: CGPoint(x: ox + rw, y: oy))
        ctx.addLine(to: CGPoint(x: ox + rw * 0.68, y: oy + rh * 0.5))
        ctx.addLine(to: CGPoint(x: ox + rw, y: oy + rh))
        ctx.addLine(to: CGPoint(x: ox, y: oy + rh))
        ctx.closePath()
        ctx.fillPath()
    }
}

/// Closure-backed NSMenuItem avoiding selector proliferation for dynamically built row context menus.
private final class ActionMenuItem: NSMenuItem {
    private let handler: () -> Void

    init(title: String, handler: @escaping () -> Void) {
        self.handler = handler
        super.init(title: title, action: #selector(invokeHandler), keyEquivalent: "")
        self.target = self
    }

    @available(*, unavailable)
    required init(coder: NSCoder) { fatalError() }

    @objc private func invokeHandler() {
        handler()
    }
}

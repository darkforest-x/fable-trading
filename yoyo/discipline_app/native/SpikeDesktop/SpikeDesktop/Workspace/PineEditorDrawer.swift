import AppKit
import SwiftUI

/// TradingView-style collapsible bottom Pine Script indicator editor drawer.
struct PineEditorDrawer: View {
    var store: WorkspaceStore
    let palette: TerminalPalette

    @State private var draftCode: String = ""
    @State private var editingScriptId: String = ""
    @State private var showSyntaxHelp = false

    private var activeScript: PineUserScript? {
        store.pineScripts.first(where: { $0.id == store.selectedPineScriptId }) ?? store.pineScripts.first
    }

    private var activeEval: PineEvaluationResult? {
        guard let s = activeScript else { return nil }
        return store.activeTab.pineResults.first(where: { $0.scriptId == s.id })
    }

    var body: some View {
        VStack(spacing: 0) {
            // Top drag handle to resize drawer height smoothly
            ZStack {
                Rectangle().fill(palette.hairline).frame(height: 1)
                Capsule()
                    .fill(palette.textMuted.opacity(0.45))
                    .frame(width: 36, height: 3)
            }
            .frame(height: 7)
            .contentShape(Rectangle())
            .onHover { inside in
                if inside { NSCursor.resizeUpDown.push() } else { NSCursor.pop() }
            }
            .gesture(
                DragGesture(minimumDistance: 1)
                    .onChanged { val in
                        let next = store.pineDrawerHeight - val.translation.height
                        store.pineDrawerHeight = min(520, max(165, next))
                    }
            )

            headerBar

            PineCodeTextView(
                text: $draftCode,
                darkMode: palette.darkChrome,
                onSaveShortcut: { saveAndApply(enable: true) }
            )
            .frame(maxWidth: .infinity, maxHeight: .infinity)

            statusFooter
        }
        .frame(height: store.pineDrawerHeight)
        .background(store.glassMode.isTranslucent ? Color.clear : palette.sidebarBg)
        .onAppear { syncFromStore() }
        .onChange(of: store.selectedPineScriptId) { _, _ in syncFromStore() }
    }

    private var headerBar: some View {
        HStack(spacing: 8) {
            Menu {
                ForEach(store.pineScripts) { s in
                    Button {
                        store.selectedPineScriptId = s.id
                    } label: {
                        HStack {
                            Text(s.enabled ? "● \(s.name)" : s.name)
                            if s.id == activeScript?.id { Image(systemName: "checkmark") }
                        }
                    }
                }
                Divider()
                Button("新建空白 Pine 脚本") {
                    let created = store.createBlankPineScript()
                    store.selectedPineScriptId = created.id
                    syncFromStore()
                }
                Menu("从模板新建") {
                    ForEach(PineUserScript.builtInTemplates) { tpl in
                        Button(tpl.name) {
                            let created = store.createPineScriptFromTemplate(tpl)
                            store.selectedPineScriptId = created.id
                            syncFromStore()
                        }
                    }
                }
            } label: {
                HStack(spacing: 5) {
                    Text("Pine 编辑器")
                        .font(.system(size: 11.5, weight: .semibold))
                        .foregroundStyle(palette.textSecondary)
                    Text("·")
                        .foregroundStyle(palette.textMuted)
                    Text(activeScript?.name ?? "未命名脚本")
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(palette.textPrimary)
                        .lineLimit(1)
                    Image(systemName: "chevron.down")
                        .font(.system(size: 9, weight: .medium))
                        .foregroundStyle(palette.textSecondary)
                }
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .background(palette.rowHoverBg)
                .clipShape(RoundedRectangle(cornerRadius: 4))
            }
            .menuStyle(.borderlessButton)
            .menuIndicator(.hidden)
            .fixedSize()

            Button {
                let created = store.createBlankPineScript()
                store.selectedPineScriptId = created.id
                syncFromStore()
            } label: {
                HStack(spacing: 3) {
                    Image(systemName: "plus")
                        .font(.system(size: 10, weight: .semibold))
                    Text("新建")
                        .font(.system(size: 11, weight: .medium))
                }
                .foregroundStyle(palette.textSecondary)
                .padding(.horizontal, 7)
                .padding(.vertical, 4)
                .background(palette.rowHoverBg)
                .clipShape(RoundedRectangle(cornerRadius: 4))
            }
            .buttonStyle(.plain)

            Spacer()

            Button {
                showSyntaxHelp.toggle()
            } label: {
                Image(systemName: "questionmark.circle")
                    .font(.system(size: 12))
                    .foregroundStyle(palette.textSecondary)
                    .frame(width: 24, height: 24)
            }
            .buttonStyle(.plain)
            .help("查看支持的 Pine 语法与函数")
            .popover(isPresented: $showSyntaxHelp, arrowEdge: .top) {
                syntaxHelpPopover
            }

            if let cur = activeScript {
                Button {
                    saveAndApply(enable: !cur.enabled)
                } label: {
                    Text(cur.enabled ? "从图表隐藏" : "添加到图表")
                        .font(.system(size: 11, weight: .medium))
                        .foregroundStyle(palette.textPrimary)
                        .padding(.horizontal, 9)
                        .padding(.vertical, 4)
                        .background(palette.controlActiveBg)
                        .clipShape(RoundedRectangle(cornerRadius: 4))
                }
                .buttonStyle(.plain)

                Button {
                    saveAndApply(enable: true)
                } label: {
                    Text("保存并更新 (⌘S)")
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundStyle(palette.solidActiveFg)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 4)
                        .background(palette.solidActiveBg)
                        .clipShape(RoundedRectangle(cornerRadius: 4))
                }
                .buttonStyle(.plain)

                if store.pineScripts.count > 1 {
                    Button {
                        store.deletePineScript(id: cur.id)
                        syncFromStore()
                    } label: {
                        Image(systemName: "trash")
                            .font(.system(size: 11))
                            .foregroundStyle(palette.textSecondary)
                            .frame(width: 24, height: 24)
                    }
                    .buttonStyle(.plain)
                    .help("删除当前脚本")
                }
            }

            Button {
                withAnimation(.easeOut(duration: 0.16)) {
                    store.showPineEditor = false
                }
            } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 11, weight: .semibold))
                    .foregroundStyle(palette.textSecondary)
                    .frame(width: 24, height: 24)
            }
            .buttonStyle(.plain)
            .help("收起 Pine 编辑器")
        }
        .padding(.horizontal, 12)
        .frame(height: 34)
        .background(palette.chromeBg)
        .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline).frame(height: 1) }
    }

    private var statusFooter: some View {
        HStack(spacing: 8) {
            if let err = store.pineLastError ?? activeEval?.error {
                Circle().fill(palette.bear).frame(width: 6, height: 6)
                Text("第 \(err.line) 行：\(err.message)")
                    .font(.system(size: 11))
                    .foregroundStyle(palette.bear)
                    .lineLimit(1)
            } else if let cur = activeScript {
                Circle().fill(cur.enabled ? palette.bull : palette.textMuted).frame(width: 6, height: 6)
                if cur.enabled, let ev = activeEval {
                    Text("已叠加到主图 · \(ev.plots.count) 条曲线 / \(ev.fills.count) 填充 / \(ev.shapes.count) 标记")
                        .font(.system(size: 10.5))
                        .foregroundStyle(palette.textSecondary)
                } else {
                    Text("未叠加 · 点击「保存并更新」即刻应用到 K 线图")
                        .font(.system(size: 10.5))
                        .foregroundStyle(palette.textMuted)
                }
            }
            Spacer()
            Text("Pine 轻量主图引擎 (v5/v6 子集)")
                .font(.system(size: 10))
                .foregroundStyle(palette.textMuted)
        }
        .padding(.horizontal, 12)
        .frame(height: 24)
        .background(palette.chromeBg)
        .overlay(alignment: .top) { Rectangle().fill(palette.hairline).frame(height: 1) }
    }

    private var syntaxHelpPopover: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("支持的高频 Pine 语法子集")
                .font(.system(size: 12, weight: .semibold))
            Text("• 声明与参数：indicator(...), input.int / float / bool / color / source")
            Text("• 内置序列：open, high, low, close, volume, hl2, hlc3, ohlc4, expr[n]")
            Text("• 指标函数：ta.sma, ta.ema, ta.wma, ta.rma, ta.vwap, ta.stdev, ta.highest, ta.lowest, ta.atr, ta.tr, ta.rsi, ta.bb, ta.crossover, ta.crossunder, ta.change")
            Text("• 数学与颜色：math.*, nz(), na(), color.new(), #RRGGBB, 三元 cond ? a : b")
            Text("• 主图绘制：plot(), hline(), fill(p1, p2, ...), plotshape(), bgcolor()")
            Text("注：不支持 strategy 策略、request.security 多周期与 table/box 对象。")
                .foregroundStyle(.secondary)
        }
        .font(.system(size: 11))
        .padding(14)
        .frame(width: 390)
    }

    private func syncFromStore() {
        guard let cur = activeScript else { return }
        if editingScriptId != cur.id || draftCode.isEmpty {
            editingScriptId = cur.id
            draftCode = cur.code
        }
    }

    private func saveAndApply(enable: Bool) {
        guard let cur = activeScript else { return }
        store.updatePineScript(id: cur.id, code: draftCode, enabled: enable)
    }
}

/// Native monospaced AppKit code editor with smart quotes/dashes disabled so Pine syntax stays pristine.
private struct PineCodeTextView: NSViewRepresentable {
    @Binding var text: String
    let darkMode: Bool
    var onSaveShortcut: () -> Void

    func makeCoordinator() -> Coordinator { Coordinator(parent: self) }

    func makeNSView(context: Context) -> NSScrollView {
        let scroll = NSScrollView()
        scroll.hasVerticalScroller = true
        scroll.hasHorizontalScroller = false
        scroll.borderType = .noBorder
        scroll.drawsBackground = true

        let tv = PineSaveAwareTextView()
        tv.onSaveShortcut = onSaveShortcut
        tv.delegate = context.coordinator
        tv.isEditable = true
        tv.isSelectable = true
        tv.isRichText = false
        tv.allowsUndo = true
        tv.isAutomaticQuoteSubstitutionEnabled = false
        tv.isAutomaticDashSubstitutionEnabled = false
        tv.isAutomaticTextReplacementEnabled = false
        tv.isAutomaticSpellingCorrectionEnabled = false
        tv.textContainerInset = NSSize(width: 10, height: 8)
        tv.font = NSFont.monospacedSystemFont(ofSize: 12.5, weight: .regular)
        tv.autoresizingMask = [.width]
        tv.isVerticallyResizable = true
        tv.isHorizontallyResizable = false
        tv.textContainer?.widthTracksTextView = true
        applyAppearance(tv, scroll: scroll)
        tv.string = text

        scroll.documentView = tv
        return scroll
    }

    func updateNSView(_ scroll: NSScrollView, context: Context) {
        context.coordinator.parent = self
        guard let tv = scroll.documentView as? PineSaveAwareTextView else { return }
        tv.onSaveShortcut = onSaveShortcut
        applyAppearance(tv, scroll: scroll)
        if tv.string != text {
            let sel = tv.selectedRange()
            tv.string = text
            let safeLoc = min(sel.location, (text as NSString).length)
            tv.setSelectedRange(NSRange(location: safeLoc, length: 0))
        }
    }

    private func applyAppearance(_ tv: NSTextView, scroll: NSScrollView) {
        let bg = darkMode ? NSColor(srgbRed: 0.04, green: 0.04, blue: 0.05, alpha: 1) : NSColor(srgbRed: 0.985, green: 0.988, blue: 0.992, alpha: 1)
        let fg = darkMode ? NSColor(srgbRed: 0.92, green: 0.93, blue: 0.95, alpha: 1) : NSColor(srgbRed: 0.08, green: 0.10, blue: 0.14, alpha: 1)
        scroll.backgroundColor = bg
        tv.backgroundColor = bg
        tv.textColor = fg
        tv.insertionPointColor = fg
    }

    final class Coordinator: NSObject, NSTextViewDelegate {
        var parent: PineCodeTextView
        init(parent: PineCodeTextView) { self.parent = parent }
        func textDidChange(_ notification: Notification) {
            guard let tv = notification.object as? NSTextView else { return }
            if parent.text != tv.string {
                parent.text = tv.string
            }
        }
    }
}

private final class PineSaveAwareTextView: NSTextView {
    var onSaveShortcut: (() -> Void)?

    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        let mods = event.modifierFlags.intersection(.deviceIndependentFlagsMask)
        if mods == .command, event.charactersIgnoringModifiers?.lowercased() == "s" {
            onSaveShortcut?()
            return true
        }
        return super.performKeyEquivalent(with: event)
    }
}

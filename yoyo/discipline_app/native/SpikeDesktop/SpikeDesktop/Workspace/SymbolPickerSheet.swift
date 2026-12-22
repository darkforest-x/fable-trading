import SwiftUI

/// TradingView-grade centered command-palette symbol picker:
/// - Ranked by major liquidity + real OKX 24h USDT turnover (never raw A-Z).
/// - Click anywhere outside the modal backdrop or press Esc to dismiss instantly.
/// - Supports Up/Down keyboard row selection and Enter confirm.
struct SymbolPickerSheet: View {
    var store: WorkspaceStore
    let palette: TerminalPalette
    @Binding var isPresented: Bool

    @State private var query = ""
    @State private var keyboardSymbol: String?
    @FocusState private var searchFocused: Bool

    private static let hotSymbols = ["BTC", "ETH", "SOL", "XRP", "DOGE", "SUI", "PEPE", "HYPE"]

    private var results: [MondayFibMarketItem] {
        store.rankedMarketItems(query: query, limit: 80)
    }

    var body: some View {
        ZStack {
            // Click anywhere outside to dismiss immediately
            Color.black.opacity(palette.darkChrome ? 0.56 : 0.28)
                .ignoresSafeArea()
                .onTapGesture { dismiss() }

            ScrollViewReader { proxy in
                picker(proxy: proxy)
            }
            .frame(maxWidth: 720, maxHeight: 638)
            .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: 12, isModal: true)
            .shadow(color: Color.black.opacity(0.5), radius: 26, y: 12)
            .padding(24)
        }
        .onAppear {
            if !store.symbolPickerInitialQuery.isEmpty {
                query = store.symbolPickerInitialQuery
                store.symbolPickerInitialQuery = ""
            }
            keyboardSymbol = nil
            searchFocused = true
        }
        .onExitCommand { dismiss() }
    }

    private func picker(proxy: ScrollViewProxy) -> some View {
        let matches = results
        let selected = keyboardSymbol.flatMap { symbol in matches.firstIndex { $0.symbol == symbol } } ?? 0
        return VStack(spacing: 0) {
            HStack(spacing: 10) {
                Image(systemName: "magnifyingglass")
                    .font(.system(size: 17, weight: .medium))
                    .foregroundStyle(palette.textSecondary)
                TextField(store.symbolPickerAddToWatchlist ? "搜索并添加到自选…" : "搜索合约，例如 BTC / ETH / SOL…", text: $query)
                    .textFieldStyle(.plain)
                    .font(.system(size: 18))
                    .foregroundStyle(palette.textPrimary)
                    .focused($searchFocused)
                    .frame(maxHeight: .infinity)
                    .contentShape(Rectangle())
                    .onTapGesture { searchFocused = true }
                    .onChange(of: query) { _, _ in keyboardSymbol = nil }
                    .onSubmit { confirmHighlighted(matches, index: selected) }

                if !query.isEmpty {
                    Button {
                        query = ""
                    } label: {
                        Image(systemName: "xmark.circle.fill")
                            .font(.system(size: 15))
                            .foregroundStyle(palette.textMuted)
                    }
                    .buttonStyle(.plain)
                }

                Button {
                    dismiss()
                } label: {
                    Image(systemName: "xmark")
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(palette.textSecondary)
                        .frame(width: 28, height: 28)
                        .background(palette.rowHoverBg)
                        .clipShape(Circle())
                }
                .buttonStyle(.plain)
                .help("关闭 (Esc 或点击空白处)")
            }
            .padding(.horizontal, 20)
            .frame(height: 60)
            .background(store.glassMode.isTranslucent ? Color.clear : palette.chromeBg)
            .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline).frame(height: 1) }

            // Quick-pick popular majors strip
            HStack(spacing: 7) {
                Text("热门")
                    .font(.system(size: 12, weight: .medium))
                    .foregroundStyle(palette.textMuted)
                ForEach(Self.hotSymbols, id: \.self) { base in
                    let sym = "\(base)-USDT-SWAP"
                    Button {
                        pick(sym)
                    } label: {
                        Text(base)
                            .font(.system(size: 12, weight: .semibold, design: .monospaced))
                            .foregroundStyle(store.activeTab.symbol == sym ? palette.solidActiveFg : palette.textSecondary)
                            .padding(.horizontal, 9)
                            .padding(.vertical, 5)
                            .background(store.activeTab.symbol == sym ? palette.solidActiveBg : palette.rowHoverBg)
                            .clipShape(RoundedRectangle(cornerRadius: 4))
                    }
                    .buttonStyle(.plain)
                }
                Spacer()
            }
            .padding(.horizontal, 20)
            .frame(height: 44)
            .background(store.glassMode.isTranslucent ? Color.clear : palette.sidebarBg)
            .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline).frame(height: 1) }

            // Column labels
            HStack(spacing: 10) {
                Text("合约 · 按主流与 24h 成交额排序")
                Spacer()
                Text("24h 成交额").frame(width: 88, alignment: .trailing)
                Text("24h 涨跌").frame(width: 82, alignment: .trailing)
                Text("最新价").frame(width: 104, alignment: .trailing)
            }
            .font(.system(size: 12, weight: .medium))
            .foregroundStyle(palette.textMuted)
            .padding(.horizontal, 20)
            .frame(height: 30)
            .background(store.glassMode.isTranslucent ? Color.clear : palette.sidebarBg)
            .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline).frame(height: 1) }

            ScrollView {
                LazyVStack(spacing: 0) {
                    ForEach(Array(matches.enumerated()), id: \.element.symbol) { index, item in
                        symbolRow(item, isHighlighted: index == selected)
                            .id(item.symbol)
                    }
                }
            }
            // Each new query starts at the top, even after a manual scroll with row zero selected.
            .id(query)
            .overlay {
                if matches.isEmpty {
                    Text(store.marketItems.isEmpty && store.okxTickers.isEmpty ? "暂无合约数据" : "未找到匹配的合约")
                        .font(.system(size: 14))
                        .foregroundStyle(palette.textSecondary)
                }
            }
        }
        .onKeyPress(.upArrow) {
            moveSelection(-1, from: selected, in: matches, proxy: proxy)
            return .handled
        }
        .onKeyPress(.downArrow) {
            moveSelection(1, from: selected, in: matches, proxy: proxy)
            return .handled
        }
    }

    private func moveSelection(_ step: Int, from index: Int, in matches: [MondayFibMarketItem], proxy: ScrollViewProxy) {
        guard !matches.isEmpty else { return }
        let next = min(max(index + step, 0), matches.count - 1)
        let symbol = matches[next].symbol
        keyboardSymbol = symbol
        // With no anchor SwiftUI scrolls only as far as needed to reveal the row.
        proxy.scrollTo(symbol)
    }

    private func symbolRow(_ item: MondayFibMarketItem, isHighlighted: Bool) -> some View {
        let ticker = store.okxTickers[item.symbol]
        let chg = ticker?.change24hPct

        return Button {
            pick(item.symbol)
        } label: {
            HStack(spacing: 10) {
                CoinAvatarView(symbol: item.symbol, size: 22)
                Text(PriceFormatter.tabSymbol(item.symbol))
                    .font(.system(size: 14, weight: .semibold))
                    .foregroundStyle(palette.textPrimary)

                if item.touches?["upper"] != nil {
                    badge("上1.618", color: palette.bear)
                }
                if item.touches?["lower"] != nil {
                    badge("下1.618", color: palette.bull)
                }

                Spacer(minLength: 4)

                Text(ticker.map { PriceFormatter.formatTurnover($0.turnover24hUsdt) } ?? "—")
                    .font(.system(size: 12.5, design: .monospaced))
                    .foregroundStyle(palette.textMuted)
                    .frame(width: 88, alignment: .trailing)

                if let chg {
                    Text(String(format: "%+.2f%%", chg))
                        .font(.system(size: 13, weight: .medium, design: .monospaced))
                        .foregroundStyle(chg >= 0 ? palette.bull : palette.bear)
                        .frame(width: 82, alignment: .trailing)
                } else {
                    Text("—")
                        .font(.system(size: 13, design: .monospaced))
                        .foregroundStyle(palette.textMuted)
                        .frame(width: 82, alignment: .trailing)
                }

                SymbolPickerPrice(store: store, symbol: item.symbol)
                    .font(.system(size: 13.5, weight: .medium, design: .monospaced))
                    .foregroundStyle(palette.textPrimary)
                    .frame(width: 104, alignment: .trailing)
            }
            .lineLimit(1)
            .padding(.horizontal, 20)
            .frame(height: 42)
            .background(isHighlighted ? palette.rowSelectedBg : Color.clear)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .modifier(SymbolPickerHover(color: palette.rowHoverBg))
        .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline.opacity(0.45)).frame(height: 1) }
    }

    private func confirmHighlighted(_ matches: [MondayFibMarketItem], index: Int) {
        guard matches.indices.contains(index) else { return }
        pick(matches[index].symbol)
    }

    private func pick(_ symbol: String) {
        if store.symbolPickerAddToWatchlist {
            store.addToWatchlist(symbol)
            store.showToast("已在自选列表中 · \(PriceFormatter.tabSymbol(symbol))")
        } else if store.activeTab.symbol != symbol || store.activeTab.replayPayload != nil {
            store.activeTab.setSymbol(symbol)
        }
        dismiss()
    }

    private func dismiss() {
        store.symbolPickerAddToWatchlist = false
        withAnimation(.easeOut(duration: 0.14)) {
            isPresented = false
        }
    }

    private func badge(_ text: String, color: Color) -> some View {
        Text(text)
            .font(.system(size: 10, weight: .semibold))
            .foregroundStyle(color)
            .padding(.horizontal, 5)
            .padding(.vertical, 1)
            .background(color.opacity(0.16))
            .clipShape(RoundedRectangle(cornerRadius: 3))
    }
}

/// Hover feedback stays inside the row so pointer movement cannot drive selection or scrolling.
private struct SymbolPickerHover: ViewModifier {
    let color: Color
    @State private var hovered = false

    func body(content: Content) -> some View {
        content
            .background(hovered ? color : Color.clear)
            .onHover { hovered = $0 }
    }
}

private struct SymbolPickerPrice: View {
    let store: WorkspaceStore
    let symbol: String

    var body: some View {
        Text(PriceFormatter.format(store.watchlistPrice(for: symbol, observingTicks: true)))
    }
}

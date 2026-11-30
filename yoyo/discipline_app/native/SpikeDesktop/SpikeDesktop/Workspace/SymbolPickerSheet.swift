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
    @State private var highlightedIndex: Int = 0
    @State private var hoveredSymbol: String?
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

            VStack(spacing: 0) {
                HStack(spacing: 8) {
                    Image(systemName: "magnifyingglass")
                        .font(.system(size: 13, weight: .medium))
                        .foregroundStyle(palette.textSecondary)
                    TextField("搜索合约，例如 BTC / ETH / SOL…", text: $query)
                        .textFieldStyle(.plain)
                        .font(.system(size: 13.5))
                        .foregroundStyle(palette.textPrimary)
                        .focused($searchFocused)
                        .onChange(of: query) { _, _ in highlightedIndex = 0 }
                        .onSubmit { confirmHighlighted() }

                    if !query.isEmpty {
                        Button {
                            query = ""
                        } label: {
                            Image(systemName: "xmark.circle.fill")
                                .font(.system(size: 12))
                                .foregroundStyle(palette.textMuted)
                        }
                        .buttonStyle(.plain)
                    }

                    Button {
                        dismiss()
                    } label: {
                        Image(systemName: "xmark")
                            .font(.system(size: 10.5, weight: .semibold))
                            .foregroundStyle(palette.textSecondary)
                            .frame(width: 22, height: 22)
                            .background(palette.rowHoverBg)
                            .clipShape(Circle())
                    }
                    .buttonStyle(.plain)
                    .help("关闭 (Esc 或点击空白处)")
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 11)
                .background(store.glassMode.isTranslucent ? Color.clear : palette.chromeBg)
                .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline).frame(height: 1) }

                // Quick-pick popular majors strip
                HStack(spacing: 5) {
                    Text("热门")
                        .font(.system(size: 10, weight: .medium))
                        .foregroundStyle(palette.textMuted)
                    ForEach(Self.hotSymbols, id: \.self) { base in
                        let sym = "\(base)-USDT-SWAP"
                        Button {
                            pick(sym)
                        } label: {
                            Text(base)
                                .font(.system(size: 10.5, weight: .semibold, design: .monospaced))
                                .foregroundStyle(store.activeTab.symbol == sym ? palette.solidActiveFg : palette.textSecondary)
                                .padding(.horizontal, 7)
                                .padding(.vertical, 3)
                                .background(store.activeTab.symbol == sym ? palette.solidActiveBg : palette.rowHoverBg)
                                .clipShape(RoundedRectangle(cornerRadius: 4))
                        }
                        .buttonStyle(.plain)
                    }
                    Spacer()
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 7)
                .background(store.glassMode.isTranslucent ? Color.clear : palette.sidebarBg)
                .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline).frame(height: 1) }

                // Column labels
                HStack {
                    Text("合约 · 按主流与24h成交额排序")
                    Spacer()
                    Text("24h额").frame(width: 64, alignment: .trailing)
                    Text("24h%").frame(width: 60, alignment: .trailing)
                    Text("最新价").frame(width: 82, alignment: .trailing)
                }
                .font(.system(size: 10, weight: .medium))
                .foregroundStyle(palette.textMuted)
                .padding(.horizontal, 14)
                .padding(.vertical, 5)
                .background(store.glassMode.isTranslucent ? Color.clear : palette.sidebarBg)
                .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline).frame(height: 1) }

                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(spacing: 0) {
                            ForEach(Array(results.enumerated()), id: \.element.symbol) { idx, item in
                                symbolRow(item, index: idx)
                                    .id(item.symbol)
                            }
                        }
                    }
                    .onChange(of: highlightedIndex) { _, nextIdx in
                        if nextIdx >= 0 && nextIdx < results.count {
                            withAnimation(.easeOut(duration: 0.1)) {
                                proxy.scrollTo(results[nextIdx].symbol, anchor: .center)
                            }
                        }
                    }
                }
            }
            .frame(width: 520, height: 470)
            .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: 10, isModal: true)
            .shadow(color: Color.black.opacity(0.5), radius: 26, y: 12)
        }
        .onAppear {
            if !store.symbolPickerInitialQuery.isEmpty {
                query = store.symbolPickerInitialQuery
                store.symbolPickerInitialQuery = ""
            }
            highlightedIndex = 0
            searchFocused = true
        }
        .onKeyPress(.upArrow) {
            if !results.isEmpty {
                highlightedIndex = max(0, highlightedIndex - 1)
            }
            return .handled
        }
        .onKeyPress(.downArrow) {
            if !results.isEmpty {
                highlightedIndex = min(results.count - 1, highlightedIndex + 1)
            }
            return .handled
        }
        .onExitCommand { dismiss() }
    }

    private func symbolRow(_ item: MondayFibMarketItem, index: Int) -> some View {
        let isHighlighted = (index == highlightedIndex)
        let isHovered = (hoveredSymbol == item.symbol)
        let ticker = store.okxTickers[item.symbol]
        let price = item.price ?? ticker?.last
        let chg = ticker?.change24hPct

        return Button {
            pick(item.symbol)
        } label: {
            HStack(spacing: 8) {
                CoinAvatarView(symbol: item.symbol, size: 19)
                Text(PriceFormatter.tabSymbol(item.symbol))
                    .font(.system(size: 12.5, weight: .semibold))
                    .foregroundStyle(palette.textPrimary)

                if item.touches?["upper"] != nil {
                    badge("上1.618", color: palette.bear)
                }
                if item.touches?["lower"] != nil {
                    badge("下1.618", color: palette.bull)
                }

                Spacer(minLength: 4)

                Text(ticker.map { PriceFormatter.formatTurnover($0.turnover24hUsdt) } ?? "—")
                    .font(.system(size: 10.5, design: .monospaced))
                    .foregroundStyle(palette.textMuted)
                    .frame(width: 64, alignment: .trailing)

                if let chg {
                    Text(String(format: "%+.2f%%", chg))
                        .font(.system(size: 11, weight: .medium, design: .monospaced))
                        .foregroundStyle(chg >= 0 ? palette.bull : palette.bear)
                        .frame(width: 60, alignment: .trailing)
                } else {
                    Text("—")
                        .font(.system(size: 11, design: .monospaced))
                        .foregroundStyle(palette.textMuted)
                        .frame(width: 60, alignment: .trailing)
                }

                Text(PriceFormatter.format(price))
                    .font(.system(size: 11.5, weight: .medium, design: .monospaced))
                    .foregroundStyle(palette.textPrimary)
                    .frame(width: 82, alignment: .trailing)
            }
            .padding(.horizontal, 14)
            .frame(height: 36)
            .background(isHighlighted ? palette.rowSelectedBg : (isHovered ? palette.rowHoverBg : Color.clear))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .onHover { inside in
            hoveredSymbol = inside ? item.symbol : (hoveredSymbol == item.symbol ? nil : hoveredSymbol)
            if inside { highlightedIndex = index }
        }
        .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline.opacity(0.45)).frame(height: 1) }
    }

    private func confirmHighlighted() {
        if highlightedIndex >= 0 && highlightedIndex < results.count {
            pick(results[highlightedIndex].symbol)
        } else if let first = results.first {
            pick(first.symbol)
        } else if !query.trimmingCharacters(in: .whitespaces).isEmpty {
            let raw = query.trimmingCharacters(in: .whitespaces).uppercased()
            let sym = raw.hasSuffix("-USDT-SWAP") ? raw : "\(raw)-USDT-SWAP"
            pick(sym)
        }
    }

    private func pick(_ symbol: String) {
        if store.symbolPickerAddToWatchlist {
            store.addToWatchlist(symbol)
            store.symbolPickerAddToWatchlist = false
        }
        store.activeTab.setSymbol(symbol)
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
            .font(.system(size: 9, weight: .semibold))
            .foregroundStyle(color)
            .padding(.horizontal, 5)
            .padding(.vertical, 1)
            .background(color.opacity(0.16))
            .clipShape(RoundedRectangle(cornerRadius: 3))
    }
}

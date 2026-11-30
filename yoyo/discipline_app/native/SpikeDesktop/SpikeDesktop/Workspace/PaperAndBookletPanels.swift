import SwiftUI

extension SignalSidebar {
    // MARK: - Live Paper Panel

    var paperPanel: some View {
        let orderedTracks = store.availableStrategyTracks.filter { store.paperTracks[$0.key] != nil }
        let fallbackKeys = store.paperTracks.keys.sorted().filter { k in !orderedTracks.contains(where: { $0.key == k }) }
        let trackNames = orderedTracks.map(\.key) + fallbackKeys
        let current = store.paperTracks[store.selectedPaperTrack]

        return VStack(spacing: 0) {
            HStack {
                Menu {
                    ForEach(trackNames, id: \.self) { name in
                        let label = store.availableStrategyTracks.first(where: { $0.key == name })?.label ?? name
                        Button(label) {
                            store.selectedPaperTrack = name
                            Task { await store.loadBookletAndBacktest(track: name) }
                        }
                    }
                } label: {
                    HStack(spacing: 4) {
                        Text(store.selectedPaperTrack)
                            .font(.system(size: 13, weight: .semibold))
                            .foregroundStyle(palette.textPrimary)
                        Image(systemName: "chevron.down")
                            .font(.system(size: 9.5, weight: .medium))
                            .foregroundStyle(palette.textSecondary)
                    }
                }
                .menuStyle(.borderlessButton)
                .menuIndicator(.hidden)
                .fixedSize()

                Spacer()

                if let eq = current?.equity {
                    let diff = eq - (current?.startEquity ?? 1000)
                    Text(String(format: "%.1fU (%+.1f)", eq, diff))
                        .font(AppFont.monoCaption(.medium))
                        .monospacedDigit()
                        .contentTransition(.numericText())
                        .foregroundStyle(diff >= 0 ? palette.bull : palette.bear)
                        .lineLimit(1)
                }
            }
            .padding(.horizontal, 12)
            .frame(height: 38)
            .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline).frame(height: 1) }

            let rawOpen = current?.sortedOpen ?? []
            let rawClosedAll = store.mergedPaperClosed(for: store.selectedPaperTrack, includeUnfunded: true)
            let skippedCount = rawOpen.filter { !$0.isFunded }.count + rawClosedAll.filter { !$0.isFunded }.count
            let visibleOpen = showUnfundedPaperSignals ? rawOpen : rawOpen.filter(\.isFunded)
            let visibleClosed = store.mergedPaperClosed(for: store.selectedPaperTrack, includeUnfunded: showUnfundedPaperSignals)
            let totalFundedClosed = store.totalFundedClosedCount(for: store.selectedPaperTrack)
            let hasMoreClosed = store.hasMorePaperClosed(for: store.selectedPaperTrack, includeUnfunded: showUnfundedPaperSignals)

            HStack(spacing: 8) {
                Button("打开小册") {
                    withAnimation(.spring(response: 0.22, dampingFraction: 0.88)) {
                        store.showBookletSheet = true
                    }
                }
                .font(.system(size: 11, weight: .medium))
                .foregroundStyle(palette.textPrimary)
                .buttonStyle(.plain)

                if skippedCount > 0 {
                    Button {
                        withAnimation(AppMotion.micro) {
                            showUnfundedPaperSignals.toggle()
                        }
                    } label: {
                        Text(showUnfundedPaperSignals ? "隐藏未开" : "含未开(\(skippedCount))")
                            .font(.system(size: 10, weight: showUnfundedPaperSignals ? .semibold : .regular))
                            .monospacedDigit()
                            .foregroundStyle(showUnfundedPaperSignals ? palette.accent : palette.textMuted)
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2)
                            .background(showUnfundedPaperSignals ? palette.accentSoft : palette.rowHoverBg)
                            .clipShape(Capsule())
                    }
                    .buttonStyle(.plain)
                    .help("默认只显示实际计资金开仓的单子；点击可查看未开仓观察信号")
                }

                Spacer()
                Button("历史开仓图 →") {
                    store.activeDockTab = .booklet
                    Task { await store.loadBookletAndBacktest(track: store.selectedPaperTrack) }
                }
                .font(.system(size: 11))
                .foregroundStyle(palette.textSecondary)
                .buttonStyle(.plain)
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 6)
            .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline).frame(height: 1) }

            ScrollView {
                LazyVStack(spacing: 0) {
                    if !visibleOpen.isEmpty {
                        sectionLabel("当前持仓 (\(visibleOpen.count))")
                        ForEach(visibleOpen) { pos in paperRow(pos, closed: false) }
                    }
                    let closedTitle = (!showUnfundedPaperSignals && totalFundedClosed > visibleClosed.count)
                        ? "已平仓 (\(visibleClosed.count)/\(totalFundedClosed))"
                        : "近期已平仓 (\(visibleClosed.count))"
                    sectionLabel(closedTitle)
                    if visibleClosed.isEmpty {
                        Text("暂无已平仓实单")
                            .font(.system(size: 11))
                            .foregroundStyle(palette.textMuted)
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 28)
                    } else {
                        ForEach(visibleClosed) { pos in paperRow(pos, closed: true) }
                        if hasMoreClosed {
                            Button {
                                Task { await store.loadMorePaperClosed(track: store.selectedPaperTrack) }
                            } label: {
                                Text(store.paperHistoryLoading ? "加载中…" : "加载更多已平仓实单 (\(visibleClosed.count)/\(totalFundedClosed))")
                                    .font(.system(size: 11, weight: .medium))
                                    .foregroundStyle(palette.textSecondary)
                                    .frame(maxWidth: .infinity)
                                    .padding(.vertical, 9)
                            }
                            .buttonStyle(.plain)
                            .disabled(store.paperHistoryLoading)
                        }
                    }
                }
            }
        }
    }

    func sectionLabel(_ title: String) -> some View {
        HStack {
            Text(title)
                .font(.system(size: 10.5, weight: .medium))
                .foregroundStyle(palette.textMuted)
            Spacer()
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 5)
        .background(palette.rowHoverBg.opacity(0.65))
    }

    func paperRow(_ pos: PaperPositionItem, closed: Bool) -> some View {
        let selected = (store.selectedPaperPositionId == pos.id && store.activeTab.symbol == pos.symbol && store.activeTab.replayPayload == nil)
        return Button {
            store.selectPaperPosition(pos)
        } label: {
            HStack(spacing: 6) {
                CoinAvatarView(symbol: pos.symbol, size: 17)
                VStack(alignment: .leading, spacing: 1) {
                    HStack(spacing: 4) {
                        Text(PriceFormatter.shortSymbol(pos.symbol))
                            .font(.system(size: 12, weight: .medium))
                            .foregroundStyle(palette.textPrimary)
                        Text(pos.side >= 0 ? "多" : "空")
                            .font(.system(size: 9, weight: .semibold))
                            .foregroundStyle(pos.side >= 0 ? palette.bull : palette.bear)
                    }
                    Text(PriceFormatter.shanghaiShort(ms: closed ? pos.exitMs : pos.fillMs))
                        .font(.system(size: 9.5))
                        .monospacedDigit()
                        .foregroundStyle(palette.textMuted)
                }
                Spacer()
                if !pos.isFunded {
                    Text("未开")
                        .font(.system(size: 10, weight: .medium))
                        .foregroundStyle(palette.textMuted)
                        .padding(.horizontal, 5.5)
                        .padding(.vertical, 1.5)
                        .background(palette.rowHoverBg)
                        .clipShape(Capsule())
                } else if let pnl = pos.pnl {
                    Text(String(format: "%+.2fU", pnl))
                        .font(.system(size: 11.5, weight: .medium))
                        .monospacedDigit()
                        .foregroundStyle(pnl >= 0 ? palette.bull : palette.bear)
                        .lineLimit(1)
                } else {
                    Text(PriceFormatter.format(pos.entry))
                        .font(.system(size: 11.5))
                        .monospacedDigit()
                        .foregroundStyle(palette.textSecondary)
                        .lineLimit(1)
                }
            }
            .padding(.horizontal, 10)
            .frame(height: 35)
            .background(
                RoundedRectangle(cornerRadius: 6)
                    .fill(selected ? palette.rowSelectedBg : Color.clear)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 6)
                    .stroke(selected ? palette.textSecondary.opacity(0.65) : Color.clear, lineWidth: 1.2)
            )
            .padding(.horizontal, 4)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .overlay(alignment: .bottom) {
            if !selected { Rectangle().fill(palette.hairline.opacity(0.4)).frame(height: 1).padding(.horizontal, 10) }
        }
        .contextMenu {
            Button("在当前标签页看图") { store.selectPaperPosition(pos) }
            if pos.isFunded {
                Button("在历史开仓回放中打开") {
                    store.openPaperTradeInReplay(pos, track: store.selectedPaperTrack)
                }
            }
            Button("在新标签页打开") {
                let t = (pos.fillMs ?? 0) > 0 ? (pos.fillMs ?? 0) / 1000.0 : nil
                store.openTab(symbol: pos.symbol, period: store.activeTab.period, focusTime: t)
            }
        }
    }

    // MARK: - Booklet & Backtest Replay Panel

    var bookletBacktestPanel: some View {
        let track = store.selectedPaperTrack
        let hist = store.bookletHistory[track]
        let page = store.backtestPages[track]

        return VStack(spacing: 0) {
            HStack {
                Menu {
                    ForEach(store.availableStrategyTracks) { info in
                        Button(info.label) {
                            Task { await store.loadBookletAndBacktest(track: info.key) }
                        }
                    }
                } label: {
                    HStack(spacing: 4) {
                        Text(track)
                            .font(.system(size: 13, weight: .semibold))
                            .foregroundStyle(palette.textPrimary)
                        Image(systemName: "chevron.down")
                            .font(.system(size: 9.5, weight: .medium))
                            .foregroundStyle(palette.textSecondary)
                    }
                }
                .menuStyle(.borderlessButton)
                .menuIndicator(.hidden)
                .fixedSize()

                Spacer()

                Button("完整小册 ↗") {
                    withAnimation(.spring(response: 0.22, dampingFraction: 0.88)) {
                        store.showBookletSheet = true
                    }
                }
                .font(.system(size: 11, weight: .medium))
                .foregroundStyle(palette.textSecondary)
                .buttonStyle(.plain)
            }
            .padding(.horizontal, 12)
            .frame(height: 38)
            .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline).frame(height: 1) }

            if let summary = hist?.summary {
                HStack(spacing: 8) {
                    miniStat("期末", summary.end.map { $0 >= 10000 ? String(format: "%.1f万U", $0 / 10000) : String(format: "%.0fU", $0) } ?? "—", palette.bull)
                    miniStat("回撤", summary.maxDrawdownPct.map { String(format: "-%.1f%%", abs($0)) } ?? "—", palette.bear)
                    miniStat("胜率", summary.winPct.map { String(format: "%.1f%%", $0) } ?? "—", palette.textPrimary)
                    miniStat("笔数", summary.trades.map { "\(Int($0))" } ?? "—", palette.textSecondary)
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 7)
                .background(palette.rowHoverBg.opacity(0.6))
                .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline).frame(height: 1) }
            }

            HStack(spacing: 6) {
                TextField("搜合约，如 WCT / ETH…", text: Binding(
                    get: { store.backtestSearch },
                    set: { store.backtestSearch = $0 }
                ))
                .textFieldStyle(.plain)
                .font(.system(size: 11.5))
                .onSubmit {
                    Task { await store.loadBookletAndBacktest(track: track) }
                }
                if !store.backtestSearch.isEmpty {
                    Button {
                        store.backtestSearch = ""
                        Task { await store.loadBookletAndBacktest(track: track) }
                    } label: {
                        Image(systemName: "xmark.circle.fill")
                            .font(.system(size: 11))
                            .foregroundStyle(palette.textMuted)
                    }
                    .buttonStyle(.plain)
                }
                HStack(spacing: 2) {
                    ForEach(BacktestOriginFilter.allCases) { opt in
                        let active = store.backtestOriginFilter == opt
                        let paperCnt = page?.paperSummary?.count ?? 0
                        let title = (opt == .paper && paperCnt > 0) ? "模拟(\(paperCnt))" : opt.label
                        Button {
                            guard store.backtestOriginFilter != opt else { return }
                            store.backtestOriginFilter = opt
                            Task { await store.loadBookletAndBacktest(track: track) }
                        } label: {
                            Text(title)
                                .font(.system(size: 9.5, weight: active ? .semibold : .regular))
                                .monospacedDigit()
                                .foregroundStyle(active ? palette.accent : palette.textMuted)
                                .padding(.horizontal, 5)
                                .padding(.vertical, 2)
                                .background(active ? palette.accentSoft : Color.clear)
                                .clipShape(Capsule())
                        }
                        .buttonStyle(.plain)
                    }
                }
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 6)
            .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline).frame(height: 1) }

            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(spacing: 0) {
                        if let rows = page?.rows, !rows.isEmpty {
                            ForEach(rows) { row in
                                backtestTradeRow(row, track: track)
                                    .id(row.id)
                            }
                            if page?.hasMore == true {
                                Button {
                                    Task { await store.loadBookletAndBacktest(track: track, appendOffset: rows.count) }
                                } label: {
                                    Text("加载更多历史开仓 (\(rows.count)/\(page?.total ?? 0))")
                                        .font(.system(size: 11, weight: .medium))
                                        .foregroundStyle(palette.textSecondary)
                                        .frame(maxWidth: .infinity)
                                        .padding(.vertical, 9)
                                }
                                .buttonStyle(.plain)
                            }
                        } else if store.backtestLoading {
                            ProgressView().padding(20)
                        } else {
                            Text("该策略暂无历史开仓列表（点上方查看小册）")
                                .font(.system(size: 11))
                                .foregroundStyle(palette.textMuted)
                                .padding(20)
                        }
                    }
                    .padding(.vertical, 2)
                }
                .onChange(of: store.selectedBacktestTradeId) { _, nextId in
                    if let nextId {
                        withAnimation(.easeOut(duration: 0.14)) {
                            proxy.scrollTo(nextId, anchor: .center)
                        }
                    }
                }
            }
        }
        .task(id: track) {
            await store.loadBookletAndBacktest(track: track)
        }
    }

    func miniStat(_ label: String, _ value: String, _ color: Color) -> some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(label).font(.system(size: 9.5)).foregroundStyle(palette.textMuted)
            Text(value).font(.system(size: 11, weight: .semibold)).monospacedDigit().foregroundStyle(color).lineLimit(1)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    func backtestTradeRow(_ row: BacktestTradeRow, track: String) -> some View {
        let selected = (store.selectedBacktestTradeId == row.id && store.activeTab.replayPayload?.track == track)
        let pnl = row.pnl ?? 0
        return Button {
            store.selectBacktestTrade(row, track: track)
        } label: {
            HStack(spacing: 6) {
                CoinAvatarView(symbol: row.swapSymbol, size: 17)
                VStack(alignment: .leading, spacing: 1) {
                    HStack(spacing: 4) {
                        Text(row.symbol.replacingOccurrences(of: "USDT", with: ""))
                            .font(.system(size: 12, weight: .medium))
                            .foregroundStyle(palette.textPrimary)
                            .lineLimit(1)
                        Text(row.side >= 0 ? "多" : "空")
                            .font(.system(size: 9, weight: .semibold))
                            .foregroundStyle(row.side >= 0 ? palette.bull : palette.bear)
                        if row.isPaper {
                            Text(row.isOpenPaper ? "持仓" : "模拟")
                                .font(.system(size: 8.5, weight: .semibold))
                                .foregroundStyle(row.isOpenPaper ? palette.bull : palette.accent)
                                .padding(.horizontal, 4)
                                .padding(.vertical, 1)
                                .background((row.isOpenPaper ? palette.bull : palette.accent).opacity(0.13))
                                .clipShape(Capsule())
                        }
                        if let score = row.entryRules?.score {
                            Text(String(format: "%.2f", score))
                                .font(.system(size: 9.5))
                                .monospacedDigit()
                                .foregroundStyle(palette.warn)
                        }
                    }
                    Text(PriceFormatter.shanghaiShort(ms: row.entryMs))
                        .font(.system(size: 9.5))
                        .monospacedDigit()
                        .foregroundStyle(palette.textMuted)
                        .lineLimit(1)
                }
                Spacer()
                VStack(alignment: .trailing, spacing: 1) {
                    Text(String(format: "%+.1fU", pnl))
                        .font(.system(size: 11.5, weight: .medium))
                        .monospacedDigit()
                        .foregroundStyle(pnl >= 0 ? palette.bull : palette.bear)
                        .lineLimit(1)
                    if row.isOpenPaper {
                        Text("持仓中")
                            .font(.system(size: 9.5, weight: .medium))
                            .foregroundStyle(palette.bull)
                            .lineLimit(1)
                    } else if let ret = row.returnPct {
                        Text(String(format: "%+.2f%%", ret))
                            .font(.system(size: 9.5))
                            .monospacedDigit()
                            .foregroundStyle(palette.textMuted)
                            .lineLimit(1)
                    }
                }
            }
            .padding(.horizontal, 10)
            .frame(height: 36)
            .background(
                RoundedRectangle(cornerRadius: 6)
                    .fill(selected ? palette.rowSelectedBg : Color.clear)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 6)
                    .stroke(selected ? palette.textSecondary.opacity(0.65) : Color.clear, lineWidth: 1.2)
            )
            .padding(.horizontal, 4)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .overlay(alignment: .bottom) {
            if !selected { Rectangle().fill(palette.hairline.opacity(0.4)).frame(height: 1).padding(.horizontal, 10) }
        }
    }

}

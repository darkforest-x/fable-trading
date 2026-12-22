import SwiftUI

// Stitch project 8978791379095391159, screen 17efbf03081f43518fafccbaaa86eba4
// Reference PNG 54c9132fda7140f2974ace98f9b7db81 · HTML 091a62a9a28f4eaf9b0e1804e68bfee4.
struct MarketRadarToggle: View {
    static let size: CGFloat = 28
    let radar: MarketRadarSession
    let store: WorkspaceStore
    let palette: TerminalPalette
    @State private var hovered = false

    var body: some View {
        let active = radar.visible
        let tint = (active ? palette.darkChrome : palette.darkCanvas) ? Color.cyan : palette.accent
        let shape = RoundedRectangle(cornerRadius: 6, style: .continuous)
        Button { radar.toggle(store: store) } label: {
            Image(systemName: "sparkles")
                .font(.system(size: 15, weight: .semibold))
                .foregroundStyle(tint)
                .frame(width: Self.size, height: Self.size)
                .background(active ? Color.clear : palette.canvasBg.opacity(0.94), in: shape)
                .background(tint.opacity(active ? 0.12 : 0), in: shape)
                .overlay(shape.fill(tint.opacity(hovered ? 0.12 : 0)))
                .overlay(shape.strokeBorder(tint.opacity(hovered ? 0.65 : active ? 0.38 : 0.22)))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .onHover { hovered = $0 }
        .help(active ? "收起 AI 看盘" : "AI 看盘 · 查看当前自选")
        .accessibilityLabel(active ? "收起 AI 看盘" : "打开 AI 看盘")
    }
}

// Manual control and collapsed groups: Stitch screen 51120364042740548687a53fb1a0a2ac
// PNG 6f749518890e45aeb526795698f73617 · HTML f9d800dab0624cc8917827dc3720d71f.
struct MarketRadarPanel: View {
    static let width: CGFloat = 324
    let radar: MarketRadarSession
    let store: WorkspaceStore
    let palette: TerminalPalette
    @State private var hovered: String?
    @State private var expanded: Set<MarketRadarSession.Group> = []
    @State private var showInfo = false
    @State private var showHistory = false
    @State private var showMissing = false

    private var accent: Color { palette.darkChrome ? .cyan : palette.accent }
    private var line: some View { Rectangle().fill(palette.hairline).frame(height: 1) }

    var body: some View {
        VStack(spacing: 0) {
            header
            line
            controls
            line
            ForEach(MarketRadar.pinned, id: \.self) { symbol in
                pinnedRow(symbol)
            }
            line
            if let warning = radar.historyError {
                Text(warning).font(AppFont.caption()).foregroundStyle(palette.warn)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.horizontal, 13).padding(.vertical, 6)
                line
            }
            if radar.phase == nil, !radar.historyLoading, radar.canReturnToLatest {
                HStack {
                    Label("查看历史记录", systemImage: "clock")
                        .foregroundStyle(palette.warn)
                    Spacer()
                    Button("返回最新") { radar.showLatest() }
                        .buttonStyle(.plain).foregroundStyle(accent)
                }.font(AppFont.caption(.medium)).padding(.horizontal, 13).frame(height: 30)
                line
            }
            if radar.phase != nil || radar.processed > 0 || radar.message != nil {
                coverage
                line
            }
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 0) {
                    results
                }
            }
            .id(radar.selectedHistoryID)
            .disabled(radar.historyLoading)
            line
            HStack(spacing: 5) {
                Image(systemName: "lock.shield")
                Text(radar.historySaving ? "正在保存本机记录…" : "匿名特征 · 仅供观察")
                Spacer()
                if radar.asOf != nil {
                    Text(radar.building ? "12H 月首周" : "1H 周结构")
                } else {
                    Text(RadarReview.model).font(AppFont.monoCaption())
                }
            }.font(AppFont.caption()).foregroundStyle(palette.textSecondary).padding(12)
        }
        .opacity(!radar.showingDetail ? 1 : 0)
        .allowsHitTesting(!radar.showingDetail)
        .accessibilityHidden(radar.showingDetail)
        .overlay {
            if let detail = radar.detail {
                RadarDeepPanel(radar: radar, store: store, palette: palette, detail: detail)
                    .id(detail.item.id)
            } else if let symbol = radar.loadingSymbol {
                VStack(spacing: 14) {
                    Text("\(PriceFormatter.shortSymbol(symbol)) · 单币深度分析").font(AppFont.subhead())
                    if let error = radar.loadingError {
                        Text(error).foregroundStyle(palette.warn)
                        Button("重新读取") { radar.previewSymbol(symbol, store: store) }
                    } else {
                        ProgressView().controlSize(.small)
                        Text(radar.historyLoading ? "正在读取本机快照" : "读取四周期行情 · 未调用 AI")
                            .foregroundStyle(palette.textSecondary)
                    }
                    Button("返回列表") { radar.dismissDetail() }.buttonStyle(.plain).foregroundStyle(accent)
                }.padding(16)
            }
        }
        .font(AppFont.body())
        .foregroundStyle(palette.textPrimary)
        .frame(width: Self.width)
        .background(palette.sidebarBg.opacity(store.glassMode.isTranslucent ? 0.72 : 1))
        .onChange(of: radar.phase) { _, phase in
            if phase != nil { expanded.removeAll() }
        }
        .onChange(of: radar.selectedHistoryID) { _, _ in
            expanded.removeAll()
            hovered = nil
        }
    }

    private var header: some View {
        HStack(spacing: 9) {
            MarketRadarToggle(radar: radar, store: store, palette: palette)
            Text("AI 看盘").font(.system(size: 14, weight: .semibold))
            Spacer()
            Button { showHistory.toggle() } label: {
                Label("历史", systemImage: "clock.arrow.circlepath")
                    .font(AppFont.body(.medium)).foregroundStyle(showHistory ? accent : palette.textSecondary)
                    .frame(height: 28).contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel("AI 分析历史记录")
            .help("查看或删除本机历史记录，不消耗 AI 额度")
            .popover(isPresented: $showHistory, arrowEdge: .leading) {
                RadarHistoryPopover(radar: radar, palette: palette) { showHistory = false }
            }
            tool("info.circle", "分析流程、模型与额度") { showInfo.toggle() }
                .popover(isPresented: $showInfo) {
                    VStack(alignment: .leading, spacing: 10) {
                        Text("本地筛选 → Codex 复核").font(AppFont.subhead())
                        Text("先看 BTC、ETH，再扫描当前自选。用已收盘的 12H、4H、1H、15m 核对 V3 结构和云带。纽约周一区间未定型时，结构来源为 12H 月首周，其他时间为 1H 周结构。")
                        Text("\(RadarReview.model) · \(RadarReview.effort)").font(AppFont.monoBody(.semibold))
                        Text("批量复核只发精简规则和匿名特征。单币深度分析另用 6.3 Astra Ultra，手动确认后才发四周期匿名 K 线图、对应规则与纠错摘要。两者都不继承聊天记录，不发币名、原价或账户信息。")
                        Text("全部候选每批最多 \(RadarReview.batchSize) 项。按本地结构排序保留最多 3 个优先项，其余提名仍在跟踪内。酝酿、待回踩和云带接触都不代表入场。已触发的只回看。")
                        Text("使用当前 Codex 账号额度。无候选不调用。收线只标记历史快照。手动模式下重新分析才更新列表，自动模式在打开时检查并复用有效结果。收起停止任务，不后台轮询。")
                        Text("已完成的分析和对应 K 线保存在本机。重启后恢复最近一次自选分析。可在「历史」中查看或逐条删除，回看不调用 AI。")
                    }
                    .font(AppFont.body()).lineSpacing(3).fixedSize(horizontal: false, vertical: true)
                    .padding(15).frame(width: 316)
                }
        }.padding(.horizontal, 12).frame(height: 44)
    }

    private var controls: some View {
        @Bindable var session = radar
        let busy = radar.phase != nil
        let tint = busy ? palette.textSecondary : accent
        return VStack(alignment: .leading, spacing: 9) {
            HStack {
                Text("打开时自动分析").font(AppFont.body(.medium))
                Spacer()
                Toggle("打开时自动分析", isOn: $session.autoAnalyze)
                    .toggleStyle(.switch).controlSize(.small).labelsHidden().tint(accent)
                    .help("从下次打开面板起生效，不定时扫描")
            }
            HStack(spacing: 8) {
                Button {
                    if busy { radar.stop() } else { radar.start(store: store) }
                } label: {
                    HStack(spacing: 5) {
                        Image(systemName: busy ? "stop.fill" : "sparkles")
                        Text(busy ? "停止分析" : radar.processed > 0 ? "重新分析" : "开始分析")
                    }
                    .font(AppFont.body(.medium)).foregroundStyle(tint)
                    .padding(.horizontal, 11).frame(height: 28)
                    .background(tint.opacity(0.12), in: RoundedRectangle(cornerRadius: 6))
                    .overlay(RoundedRectangle(cornerRadius: 6).stroke(tint.opacity(0.4), lineWidth: 1))
                    .contentShape(Rectangle())
                }.buttonStyle(.plain).disabled(radar.historyLoading && !busy)
                Spacer(minLength: 0)
                Text(controlHint).font(AppFont.caption()).foregroundStyle(palette.textSecondary)
                    .lineLimit(1).minimumScaleFactor(0.86)
            }
        }.padding(.horizontal, 13).padding(.vertical, 11)
    }

    private var controlHint: String {
        if radar.historyLoading { return "正在读取本机记录" }
        if radar.reviewInProgress { return "Codex 复核中 · 使用账号额度" }
        if radar.phase != nil { return "本地扫描中 · 尚未调用 AI" }
        if radar.reused { return "已复用结果 · 未重复调用" }
        return radar.autoAnalyze ? "下次打开时分析 · 不后台轮询" : "手动模式 · 打开不消耗额度"
    }

    @ViewBuilder private var results: some View {
        if radar.historyLoading && radar.processed == 0 {
            ProgressView().controlSize(.small).frame(maxWidth: .infinity).padding(.vertical, 28)
        } else if radar.phase != nil {
            Text("本地发现 \(radar.reviewableCount) 项待观察结构")
                .foregroundStyle(palette.textSecondary).padding(13)
        } else if radar.processed == 0 {
            messageBlock("scope", "核对当前自选", "本地筛选后，AI 分批复核全部候选。\n没有候选时不调用 AI。")
        } else {
            if !radar.selected.isEmpty {
                HStack(spacing: 7) {
                    Text("AI 优先观察")
                    Text("\(radar.picks.count)").font(AppFont.monoCaption(.semibold)).foregroundStyle(accent)
                }.font(AppFont.body(.medium)).padding(.horizontal, 13).frame(height: 35)
                ForEach(radar.selected) { item in row(item, priority: true) }
            } else if !radar.reviewed.isEmpty && !radar.canResume {
                messageBlock("checkmark.circle", "暂无优先观察项", "全部候选已复核，可展开查看分组。")
            } else if radar.reviewableCount == 0 && radar.message == nil {
                messageBlock("scope", radar.checked == 0 ? "数据不完整" : "已核对合约暂无候选", "未调用 AI")
            }
            let groups = radar.foldedRows
            ForEach(MarketRadarSession.Group.allCases, id: \.self) { group in
                if let items = groups[group] {
                    disclosure(group, items: items)
                }
            }
        }
    }

    private func messageBlock(_ icon: String, _ title: String, _ detail: String) -> some View {
        VStack(spacing: 8) {
            Image(systemName: icon).font(.system(size: 19)).foregroundStyle(palette.textSecondary)
            Text(title).font(AppFont.subhead())
            Text(detail).font(AppFont.caption()).lineSpacing(3).multilineTextAlignment(.center)
                .foregroundStyle(palette.textSecondary)
        }.frame(maxWidth: .infinity).padding(.vertical, 29)
    }

    private var coverage: some View {
        VStack(alignment: .leading, spacing: 7) {
            if radar.phase != nil || radar.processed > 0 {
                if !radar.queue.isEmpty {
                    HStack(spacing: 5) {
                        Text("已核对").foregroundStyle(palette.textSecondary)
                        Text("\(radar.checked)/\(radar.queue.count)").font(AppFont.monoBody(.semibold))
                        if radar.asOf != nil && radar.queue.count > radar.watchlistCount {
                            Text("含额外常驻 \(radar.queue.count - radar.watchlistCount)").font(AppFont.caption())
                        }
                        Spacer()
                        if let date = radar.asOf {
                            RadarSnapshotTime(radar: radar, date: date, palette: palette)
                        }
                    }
                    GeometryReader { geo in
                        Capsule().fill(palette.hairline).overlay(alignment: .leading) {
                            Capsule().fill(LinearGradient(colors: [accent, palette.bull], startPoint: .leading, endPoint: .trailing))
                                .frame(width: geo.size.width * CGFloat(radar.processed) / CGFloat(max(1, radar.queue.count)))
                        }
                    }.frame(height: 2)
                }
                HStack(spacing: 6) {
                    if let phase = radar.phase {
                        ProgressView().controlSize(.mini)
                        Text(phase).foregroundStyle(accent)
                        if radar.processed < radar.queue.count {
                            Text("· 剩 \(radar.queue.count - radar.processed)").monospacedDigit()
                        }
                    } else if radar.processed > 0 {
                        Text("AI 复核 \(radar.reviewed.count)/\(radar.reviewableCount) · 优先 \(radar.picks.count)")
                    }
                    Spacer(minLength: 0)
                    if !radar.unavailable.isEmpty {
                        Button("缺数据 \(radar.unavailable.count) ⓘ") { showMissing.toggle() }
                            .buttonStyle(.plain).foregroundStyle(palette.warn)
                            .popover(isPresented: $showMissing) {
                                ScrollView {
                                    Text("未计入已核对\n" + radar.queue.filter { radar.unavailable.contains($0) }.map(PriceFormatter.shortSymbol).joined(separator: "、"))
                                        .frame(maxWidth: .infinity, alignment: .leading).padding()
                                }.frame(width: 244, height: 140)
                            }
                    }
                }.font(AppFont.caption()).foregroundStyle(palette.textSecondary)
            }
            if let message = radar.message {
                Text(message).foregroundStyle(palette.warn).fixedSize(horizontal: false, vertical: true)
                if radar.canResume {
                    Button { radar.resume(store: store) } label: {
                        Label(radar.resumeTitle, systemImage: "play.fill")
                            .font(AppFont.body(.medium)).foregroundStyle(accent)
                    }.buttonStyle(.plain).help("继续上次中断的快照。已完成的批次不再提交，超时后缩小批次，使用 Codex 额度。")
                }
            }
        }.padding(.horizontal, 13).padding(.vertical, 10)
    }

    private func directions(_ clouds: [Int]) -> some View {
        HStack(spacing: 3) {
            ForEach(MarketRadar.periods.indices, id: \.self) { i in
                let d = clouds.indices.contains(i) ? clouds[i] : 0
                Text(MarketRadar.periods[i].label + (d > 0 ? "↑" : d < 0 ? "↓" : "–"))
                    .font(AppFont.monoMicro()).frame(width: i == 0 || i == 3 ? 29 : 23)
                    .foregroundStyle(d == 0 ? palette.textMuted : d > 0 ? palette.bull : palette.bear)
            }
        }.fixedSize()
    }

    // Use the watchlist's symbol key, even when multiple setups share the same coin.
    private func flagButton(_ symbol: String, hovered: Bool) -> some View {
        let flag = store.flagColor(for: symbol)
        let action = flag.map { "移出\($0.title)" } ?? "加入\(store.lastUsedFlagColor.title)"
        return Button { store.toggleFlag(for: symbol) } label: {
            FlagRibbonShape()
                .fill(flag.map { Color(hex: $0.hex) } ?? (hovered ? palette.textMuted.opacity(0.68) : .clear))
                .frame(width: 11, height: 12)
                .frame(width: 23, height: 28)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel("\(PriceFormatter.shortSymbol(symbol)) · \(action)")
        .accessibilityIdentifier("radar.flag.\(symbol)")
        .help("单击\(action) · 右键选择标签颜色")
    }

    @ViewBuilder private func flagMenu(_ symbol: String) -> some View {
        let current = store.flagColor(for: symbol)
        ForEach(SymbolFlagColor.allCases) { color in
            Button { store.setFlag(color, for: symbol) } label: {
                Label(color.title, systemImage: current == color ? "checkmark" : "flag.fill")
                    .foregroundStyle(Color(hex: color.hex))
            }
        }
        if current != nil {
            Divider()
            Button("取消标签") { store.setFlag(nil, for: symbol) }
        }
    }

    private func pinnedRow(_ symbol: String) -> some View {
        let result = radar.pinnedResults[symbol]
        let best = result?.rows.sorted(by: RadarObservation.ranked).first
        let status: String
        if radar.unavailable.contains(symbol) { status = "数据不足" }
        else if let best {
            status = !best.reviewable ? "已触发" : best.evidence.manualOnly ? "区间外待核" : best.cloudOnly ? "云带观察" : best.kind.rawValue
        } else if result != nil { status = "暂无信号" }
        else { status = radar.phase == nil ? "待分析" : "核对中" }

        return HStack(spacing: 2) {
            flagButton(symbol, hovered: hovered == symbol).padding(.leading, 5)
            Button {
                radar.open(symbol, store: store)
            } label: {
                HStack(spacing: 5) {
                    CoinAvatarView(symbol: symbol, size: 16)
                    Text(PriceFormatter.shortSymbol(symbol)).font(AppFont.subhead()).fixedSize()
                    Spacer(minLength: 0)
                    if let result {
                        directions(result.clouds)
                    } else if let price = store.rawQuotesSnapshot[symbol] ?? store.okxTickers[symbol]?.last, price > 0 {
                        Text(PriceFormatter.format(price)).font(AppFont.monoCaption()).foregroundStyle(palette.textSecondary)
                    }
                    Spacer(minLength: 0)
                    Text(status).font(AppFont.caption()).lineLimit(1).minimumScaleFactor(0.84)
                        .frame(width: 52, alignment: .trailing)
                        .foregroundStyle(radar.unavailable.contains(symbol) ? palette.warn : palette.textSecondary)
                }.frame(height: 32).contentShape(Rectangle())
            }.buttonStyle(.plain)
            .help("切换币种 · 保持主图 \(store.activeTab.period.label)")
            Button {
                if radar.selectedHistoryID != nil, let candidate = result?.rows.first(where: \.reviewable) {
                    radar.preview(candidate, store: store)
                } else {
                    radar.previewSymbol(symbol, store: store)
                }
            } label: {
                Image(systemName: "sparkles").font(.system(size: 12, weight: .medium))
                    .foregroundStyle(accent).frame(width: 24, height: 22)
                    .background(accent.opacity(0.1), in: RoundedRectangle(cornerRadius: 5))
                    .contentShape(Rectangle())
            }.buttonStyle(.plain).padding(.trailing, 10)
                .accessibilityLabel("\(PriceFormatter.shortSymbol(symbol)) · AI 分析")
                .help(radar.selectedHistoryID != nil && result?.rows.contains(where: \.reviewable) == true
                      ? "查看本轮单币快照" : "单币深度分析 · 先预览最新行情")
        }
        .background(hovered == symbol ? palette.rowHoverBg : .clear)
        .contentShape(Rectangle())
        .onHover { hovered = $0 ? symbol : nil }
        .contextMenu { flagMenu(symbol) }
    }

    private func tool(_ icon: String, _ title: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: icon).font(.system(size: 13, weight: .medium))
                .frame(width: 23, height: 26).contentShape(Rectangle())
        }.buttonStyle(.plain).foregroundStyle(palette.textSecondary).help(title).accessibilityLabel(title)
    }

    @ViewBuilder private func disclosure(_ group: MarketRadarSession.Group, items: [RadarObservation]) -> some View {
        let isOpen = expanded.contains(group)
        Button {
            if isOpen { expanded.remove(group) } else { expanded.insert(group) }
        } label: {
            HStack(spacing: 9) {
                Text(group.rawValue)
                Spacer()
                Text("\(items.count)").font(AppFont.monoCaption(.medium))
                Image(systemName: isOpen ? "chevron.down" : "chevron.right")
                    .font(.system(size: 10)).frame(width: 10)
            }
            .foregroundStyle(palette.textSecondary).padding(.horizontal, 13).frame(height: 35)
            .contentShape(Rectangle()).overlay(alignment: .bottom) { line }
        }.buttonStyle(.plain).accessibilityValue(isOpen ? "已展开" : "已折叠")
        if isOpen { ForEach(items) { item in row(item) } }
    }

    private func zone(_ item: RadarObservation) -> String {
        if let low = item.zoneLow, let high = item.zoneHigh {
            return "\(PriceFormatter.format(low)) – \(PriceFormatter.format(high))"
        }
        return item.level.map { "MSB \(PriceFormatter.format($0))" } ?? item.stage.rawValue
    }

    private func context(_ item: RadarObservation) -> String {
        let e = item.evidence
        if e.manualOnly { return "\n创新高前连续 \(e.outsideRun) 根 1H 收在周一高点上方，暂不计标准 M1-D" }
        guard item.cloudOnly || item.kind == .m3a || item.kind == .m3b else { return "" }
        let fan = e.fan4 == 2 && e.fan1 == 2 ? "双周期发散" : "发散未确认"
        let count = e.contacts.map { "破位后回踩 \($0) 次" } ?? "回踩次数待核"
        let volume = e.returnVolumePct.map { "回踩量为突破量的 \($0)%" } ?? "量比待核"
        return "\n\(fan) · \(count) · \(volume)\n" +
            (e.flip ? "颈线互换" : "颈线互换待核") + (e.microBreak ? " · 15m 内部已破位" : " · 15m 内部破位待核")
    }

    private func row(_ item: RadarObservation, priority: Bool = false) -> some View {
        let selected = store.activeTab.symbol == item.symbol
        let badge = item.evidence.manualOnly ? "区间外" : item.cloudOnly ? "云带" : item.kind.rawValue
        let stage = !item.reviewable ? "已触发" : item.cloudOnly ? "无 V3 确认" :
            item.stage == .msbConfirmed ? "待回踩" : "酝酿"
        let side = item.isLong ? "观察多" : "观察空"
        let inset: CGFloat = priority ? 10 : 13
        let shape = RoundedRectangle(cornerRadius: priority ? 7 : 0)
        return VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 6) {
                Color.clear.frame(width: 11, height: 12)
                CoinAvatarView(symbol: item.symbol, size: 16)
                Text(PriceFormatter.shortSymbol(item.symbol)).font(AppFont.subhead())
                    .lineLimit(1).minimumScaleFactor(0.8)
                Text(badge).font(AppFont.monoMicro()).foregroundStyle(palette.textSecondary)
                    .padding(.horizontal, 5).padding(.vertical, 2)
                    .background(palette.textMuted.opacity(0.12), in: RoundedRectangle(cornerRadius: 4))
                    .fixedSize()
                Spacer(minLength: 0)
                // Keep both action targets clear even for long tickers.
                Color.clear.frame(width: 43, height: 20)
                Text(item.reviewable ? side : "回看").font(AppFont.body(.medium))
                    .frame(width: 60 - inset, alignment: .trailing)
                    .foregroundStyle(item.isLong ? palette.bull : palette.bear)
            }
            HStack(spacing: 5) {
                Text(zone(item)).font(AppFont.monoCaption()).lineLimit(1).minimumScaleFactor(0.78)
                    .foregroundStyle(palette.textSecondary)
                Spacer(minLength: 0)
                directions(item.clouds)
            }
            Text(stage + " · 15m 收 " + PriceFormatter.format(item.lastClose) +
                 (item.hasGap ? " · FVG" : "") + (item.hasTrendline ? " · 4H 趋势线" : ""))
                .font(AppFont.caption()).foregroundStyle(priority ? accent : palette.textSecondary)
                .lineLimit(1).minimumScaleFactor(0.83)
                .padding(.trailing, item.reviewable ? 72 : 0)
        }
        .padding(.horizontal, inset).padding(.vertical, 9)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(selected ? accent.opacity(0.12) : hovered == item.id ? palette.rowHoverBg :
                        priority ? accent.opacity(0.045) : Color.clear, in: shape)
        .overlay(shape.stroke(priority ? accent.opacity(0.35) : Color.clear))
        .overlay(alignment: .bottom) { if !priority { line } }
        .overlay {
            Button { radar.open(item, store: store) } label: {
                Color.clear.contentShape(Rectangle())
            }.buttonStyle(.plain).accessibilityLabel("查看 \(item.symbol) · \(stage)")
                .help("切换币种 · 保持主图 \(store.activeTab.period.label)" + context(item))
        }
        .overlay(alignment: .topLeading) {
            flagButton(item.symbol, hovered: hovered == item.id)
                .padding(.leading, inset - 6).padding(.top, 5)
        }
        .overlay(alignment: .topTrailing) {
            Button { radar.open(item.symbol, period: item.period, store: store) } label: {
                HStack(spacing: 3) {
                    Text(item.period.label).font(AppFont.monoMicro())
                    Image(systemName: "arrow.up.right").font(.system(size: 8, weight: .semibold))
                }.foregroundStyle(accent).frame(width: 43, height: 20)
                    .background(accent.opacity(0.09), in: Capsule())
                    .overlay(Capsule().stroke(accent.opacity(0.25)))
                    .contentShape(Rectangle())
            }.buttonStyle(.plain).padding(.top, 9).padding(.trailing, 66)
                .help("切换到来源周期 \(item.period.label)")
                .accessibilityLabel("查看 \(item.symbol) 的 \(item.period.label) 来源周期")
        }
        .overlay(alignment: .bottomTrailing) {
            if item.reviewable {
                Button { radar.preview(item, store: store) } label: {
                    HStack(spacing: 3) {
                        Image(systemName: "chart.xyaxis.line").font(.system(size: 10))
                        Text(radar.hasAnswer(item) ? "查看复核" : "深度分析")
                    }
                    .font(AppFont.caption(.medium)).foregroundStyle(accent)
                    .frame(width: 68, height: 22).contentShape(Rectangle())
                }.buttonStyle(.plain).padding(.bottom, 5).padding(.trailing, 9)
                    .help("先看扫描时的四周期图，再决定是否调用 Astra Ultra")
                    .accessibilityLabel("深度分析 \(item.symbol)")
            }
        }
        .contentShape(Rectangle())
        .onHover { hovered = $0 ? item.id : nil }
        .contextMenu { flagMenu(item.symbol) }
        .padding(.horizontal, priority ? 11 : 0).padding(.bottom, priority ? 9 : 0)
    }
}


struct RadarHistoryPopover: View {
    let radar: MarketRadarSession
    let palette: TerminalPalette
    let close: () -> Void
    @State private var deleting: UUID?
    @State private var hover: UUID?

    private var accent: Color { palette.darkChrome ? .cyan : palette.accent }
    private var busy: Bool { radar.phase != nil || radar.showingDetail || radar.historyLoading || radar.historySaving }
    private var hint: String {
        if radar.historySaving { return "正在保存本机记录…" }
        if radar.historyLoading { return "正在读取本机记录…" }
        return busy ? "分析进行中，结束后可切换或删除" : "保存在本机 · 查看不消耗 AI 额度"
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 7) {
                Text("历史记录").font(AppFont.subhead())
                Text("\(radar.history.count)").font(AppFont.monoCaption()).foregroundStyle(palette.textSecondary)
                Spacer()
                Button(action: close) {
                    Image(systemName: "xmark").font(.system(size: 12)).frame(width: 24, height: 24)
                }.buttonStyle(.plain).foregroundStyle(palette.textSecondary).accessibilityLabel("关闭历史记录")
            }.padding(.horizontal, 13).frame(height: 42)
            Divider()
            if radar.history.isEmpty && (radar.historyLoading || radar.historySaving) {
                ProgressView().controlSize(.small).frame(maxWidth: .infinity).padding(.vertical, 28)
            } else if radar.history.isEmpty {
                VStack(spacing: 7) {
                    Image(systemName: "clock.arrow.circlepath").font(.system(size: 20))
                    Text("暂无历史记录").font(AppFont.body(.medium)).foregroundStyle(palette.textPrimary)
                    Text("完成自选分析或单币深度分析后自动保存。").font(AppFont.caption())
                }.foregroundStyle(palette.textSecondary).frame(maxWidth: .infinity).padding(.vertical, 24)
            } else {
                ScrollView {
                    LazyVStack(spacing: 0) {
                        ForEach(radar.history) { entry in
                            historyRow(entry)
                            Divider().padding(.horizontal, 12)
                        }
                    }
                }.frame(height: min(CGFloat(radar.history.count) * 69, 345))
            }
            if let warning = radar.historyError {
                Text(warning).font(AppFont.caption()).foregroundStyle(palette.warn)
                    .fixedSize(horizontal: false, vertical: true).padding(.horizontal, 12).padding(.top, 6)
            }
            HStack(spacing: 5) {
                Image(systemName: busy ? "hourglass" : "internaldrive")
                Text(hint)
                Spacer()
                Text("UTC+8").monospacedDigit()
            }.font(AppFont.caption()).foregroundStyle(palette.textSecondary).padding(12)
        }
        .frame(width: 334)
        .font(AppFont.body())
        .foregroundStyle(palette.textPrimary).background(palette.sidebarBg)
    }

    private func historyRow(_ entry: MarketRadarSession.HistoryEntry) -> some View {
        let current = entry.id == radar.selectedHistoryID
        let date = PriceFormatter.shanghaiFull(epochSeconds: entry.asOf.timeIntervalSince1970)
        let name = entry.symbol.map { PriceFormatter.shortSymbol($0) + " 深度分析" } ?? "自选分析"
        let symbols = entry.picks.prefix(3).map { PriceFormatter.shortSymbol($0) }.joined(separator: " · ")
        let summary = entry.symbol == nil
            ? "复核 \(entry.reviewed) · 优先 \(entry.pickCount)" + (symbols.isEmpty ? " · 核对 \(entry.checked) 币" : "   " + symbols)
            : "单币复核 · 四周期快照"
        return HStack(spacing: 6) {
            if deleting == entry.id {
                VStack(alignment: .leading, spacing: 5) {
                    Text("删除这条记录？").font(AppFont.body(.medium))
                    Text(date).font(AppFont.monoCaption()).foregroundStyle(palette.textSecondary)
                }
                Spacer()
                Button("取消") { deleting = nil }
                    .foregroundStyle(palette.textSecondary)
                Button("确认删除", role: .destructive) {
                    deleting = nil
                    radar.deleteHistory(entry.id)
                }.foregroundStyle(palette.bear).padding(.leading, 8)
            } else {
                Button {
                    radar.showHistory(entry.id)
                    close()
                } label: {
                    VStack(alignment: .leading, spacing: 6) {
                        HStack(spacing: 5) {
                            if current {
                                Image(systemName: "checkmark.circle.fill").foregroundStyle(accent)
                                    .accessibilityLabel("当前显示")
                            }
                            Text(name).font(AppFont.body(.semibold))
                            Spacer(minLength: 2)
                            Text(date).font(AppFont.monoCaption()).foregroundStyle(palette.textSecondary)
                        }.lineLimit(1).minimumScaleFactor(0.8)
                        HStack(spacing: 5) {
                            Text(summary).lineLimit(1).minimumScaleFactor(0.85)
                            if entry.answerCount > 0, entry.symbol == nil {
                                Text("深度 \(entry.answerCount)").foregroundStyle(accent)
                            }
                        }.font(AppFont.caption()).foregroundStyle(palette.textSecondary)
                    }.frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading).contentShape(Rectangle())
                }.help("查看 \(date) 的\(name)")
                Button {
                    deleting = entry.id
                } label: {
                    Image(systemName: "trash").font(.system(size: 12))
                        .foregroundStyle(palette.textSecondary)
                        .frame(width: 27, height: 32).contentShape(Rectangle())
                }.help("删除记录").accessibilityLabel("删除 \(date) 的\(name)")
            }
        }
        .buttonStyle(.plain)
        .disabled(busy)
        .padding(.horizontal, 12).frame(height: 68)
        .background(current ? accent.opacity(0.08) : hover == entry.id ? palette.rowHoverBg : .clear)
        .onHover { hover = $0 ? entry.id : nil }
    }
}

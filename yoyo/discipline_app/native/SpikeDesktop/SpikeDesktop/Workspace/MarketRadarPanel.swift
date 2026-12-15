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

struct MarketRadarPanel: View {
    static let width: CGFloat = 324
    let radar: MarketRadarSession
    let store: WorkspaceStore
    let palette: TerminalPalette
    @State private var hovered: String?
    @State private var showRunning = false
    @State private var showInfo = false
    @State private var showMissing = false

    private var accent: Color { palette.darkChrome ? .cyan : palette.accent }
    private var line: some View { Rectangle().fill(palette.hairline).frame(height: 1) }
    private var pending: [RadarObservation] { radar.rows.filter { $0.reviewable && !radar.picks.contains($0.id) } }
    private var running: [RadarObservation] { radar.rows.filter { !$0.reviewable } }

    var body: some View {
        VStack(spacing: 0) {
            header
            line
            ForEach(MarketRadar.pinned, id: \.self) { symbol in
                pinnedRow(symbol)
            }
            line
            coverage
            line
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    if !radar.selected.isEmpty {
                        section("AI 优先", radar.selected, highlighted: true)
                    } else if !radar.reviewed.isEmpty {
                        Text("AI 暂无优先项").padding(12).foregroundStyle(palette.textSecondary)
                    }
                    let models = pending.filter { !$0.cloudOnly && !$0.evidence.manualOnly }
                    let outside = pending.filter { $0.evidence.manualOnly }
                    let contacts = pending.filter(\.cloudOnly)
                    if !models.isEmpty { section("V3 待观察", models) }
                    if !outside.isEmpty { section("区间外 · 单列待核", outside) }
                    if !contacts.isEmpty { section("云带观察 · 无 V3 入场确认", contacts) }
                    if radar.phase == nil && radar.rows.allSatisfy({ !$0.reviewable }) && radar.message == nil {
                        VStack(spacing: 9) {
                            Image(systemName: "scope").font(.system(size: 22)).foregroundStyle(palette.textMuted)
                            Text(radar.checked == 0 ? "数据不完整" : "已核对合约暂无待确认机会")
                                .font(AppFont.subhead())
                            Text("没有待复核候选，未调用 Codex").foregroundStyle(palette.textMuted)
                        }.frame(maxWidth: .infinity).padding(.vertical, 32)
                    }
                    if !running.isEmpty {
                        Button { showRunning.toggle() } label: {
                            HStack {
                                Text("已触发 · 仅回看  \(running.count)")
                                Spacer()
                                Image(systemName: showRunning ? "chevron.up" : "chevron.down")
                            }.padding(12).contentShape(Rectangle())
                        }.buttonStyle(.plain).foregroundStyle(palette.textSecondary)
                        if showRunning { ForEach(running) { item in row(item) } }
                    }
                }
            }
            line
            HStack(spacing: 5) {
                Image(systemName: "lock.shield")
                Text("匿名复核 · 不下单")
                Spacer()
                if radar.asOf != nil {
                    Text(radar.building ? "纽约周一 · 12H 月首周" : "1H 周结构")
                }
            }.font(AppFont.caption()).foregroundStyle(palette.textSecondary).padding(12)
        }
        .font(AppFont.body())
        .foregroundStyle(palette.textPrimary)
        .frame(width: Self.width)
        .background(palette.sidebarBg.opacity(store.glassMode.isTranslucent ? 0.72 : 1))
    }

    private var header: some View {
        HStack(spacing: 9) {
            MarketRadarToggle(radar: radar, store: store, palette: palette)
            Text("AI 看盘").font(.system(size: 14, weight: .semibold))
            Spacer()
            tool("info.circle", "扫描范围与隐私") { showInfo.toggle() }
                .popover(isPresented: $showInfo) {
                    Text("常驻 BTC、ETH 优先，随后核对右侧已筛选的全部自选，重复合约只算一次。快照仅决定先后。收起会停止进行中的扫描，扫描完成后可在同一根 15m 内重看。跟踪供手动查看，不自动轮询。\n\n纽约周一区间未定型时核对 12H 月首周，其余时间核对 1H 周结构。云带回踩只供观察。箭头为各周期已收盘 EMA20/50 的方向。\n\n所有待观察结构和云带回踩合并匿名复核一次，已触发的只回看。AI 逐项分为优先、跟踪和暂缓，组内按结构证据排序。最多 3 项优先观察，允许为空。云带优先需 4H 和 1H 同向发散、前两次缩量回踩与颈线互换、随后 15m 内部破位。\n\n使用当前 Codex 账号额度。相同 15m 时段且候选与特征未变时复用结果。")
                        .font(AppFont.body()).lineSpacing(4).padding(14).frame(width: 296)
                }
            tool("arrow.clockwise", "重新扫描当前自选") { radar.start(store: store) }
                .disabled(radar.phase != nil)
        }.padding(.horizontal, 12).frame(height: 46)
    }

    private var coverage: some View {
        VStack(alignment: .leading, spacing: 7) {
            HStack(spacing: 5) {
                Text("已核对").foregroundStyle(palette.textSecondary)
                Text("\(radar.checked)/\(radar.queue.count)").font(AppFont.monoBody(.semibold))
                if radar.queue.count > radar.watchlistCount {
                    Text("含额外常驻 \(radar.queue.count - radar.watchlistCount)").font(AppFont.caption())
                }
                Spacer()
                if let date = radar.asOf {
                    Text(date, style: .time).monospacedDigit().foregroundStyle(palette.textSecondary)
                }
            }
            GeometryReader { geo in
                Capsule().fill(palette.hairline).overlay(alignment: .leading) {
                    Capsule().fill(LinearGradient(colors: [accent, palette.bull], startPoint: .leading, endPoint: .trailing))
                        .frame(width: geo.size.width * CGFloat(radar.processed) / CGFloat(max(1, radar.queue.count)))
                }
            }.frame(height: 2)
            HStack(spacing: 6) {
                if let phase = radar.phase {
                    ProgressView().controlSize(.mini)
                    Text(phase).foregroundStyle(accent)
                    if radar.processed < radar.queue.count {
                        Text("· 剩 \(radar.queue.count - radar.processed)").monospacedDigit()
                    }
                } else if radar.processed > 0 {
                    Text("AI 已看 \(radar.reviewed.count)/\(radar.reviewableCount) · 优先 \(radar.picks.count)")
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
            if let message = radar.message {
                Text(message).foregroundStyle(palette.warn).fixedSize(horizontal: false, vertical: true)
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

    private func pinnedRow(_ symbol: String) -> some View {
        let result = radar.pinnedResults[symbol]
        let best = result?.rows.sorted(by: RadarObservation.ranked).first
        let period = best?.period ?? (radar.building ? .h12 : .h1)
        let status: String
        if radar.unavailable.contains(symbol) { status = "数据不足" }
        else if let best {
            status = !best.reviewable ? "已触发" : best.evidence.manualOnly ? "区间外待核" : best.cloudOnly ? "云带观察" : best.kind.rawValue
        } else if result != nil { status = "暂无信号" }
        else { status = radar.phase == nil ? "未核对" : "核对中" }

        return Button {
            radar.open(symbol, period: period, store: store)
        } label: {
            HStack(spacing: 7) {
                CoinAvatarView(symbol: symbol, size: 16)
                Text(PriceFormatter.shortSymbol(symbol)).font(AppFont.subhead())
                Spacer()
                directions(result?.clouds ?? [])
                Spacer()
                Text(status).font(AppFont.caption()).frame(width: 52, alignment: .trailing)
                    .foregroundStyle(radar.unavailable.contains(symbol) ? palette.warn : palette.textSecondary)
            }.padding(.horizontal, 13).frame(height: 32)
                .background(hovered == symbol ? palette.rowHoverBg : .clear).contentShape(Rectangle())
        }.buttonStyle(.plain).onHover { hovered = $0 ? symbol : nil }
        .help("常驻 · 打开 \(period.label) 主图")
    }

    private func tool(_ icon: String, _ title: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: icon).font(.system(size: 13, weight: .medium))
                .frame(width: 23, height: 26).contentShape(Rectangle())
        }.buttonStyle(.plain).foregroundStyle(palette.textSecondary).help(title).accessibilityLabel(title)
    }

    @ViewBuilder private func section(_ title: String, _ items: [RadarObservation], highlighted: Bool = false) -> some View {
        HStack {
            Text(title).font(AppFont.caption(.semibold))
            Spacer()
            Text("\(items.count)").font(AppFont.monoCaption(.semibold))
                .padding(.horizontal, 6).padding(.vertical, 1)
                .background((highlighted ? accent : palette.textMuted).opacity(0.12), in: RoundedRectangle(cornerRadius: 4))
        }
        .foregroundStyle(highlighted ? accent : palette.textSecondary)
        .padding(.horizontal, 13).frame(height: 30)
        .background(palette.textMuted.opacity(0.06))
        ForEach(items) { item in
            row(item, priority: highlighted)
                .id((highlighted ? "priority:" : radar.reviewed.contains(item.id) ? "reviewed:" : "local:") + item.id)
        }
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
        let selected = store.activeTab.symbol == item.symbol && store.activeTab.period == item.period
        let badge = item.evidence.manualOnly ? "区间外" : item.cloudOnly ? "1H 云带" : item.kind.rawValue
        let stage = item.cloudOnly ? "仅观察 · 无 V3 确认" : "\(item.period.label) · \(item.stage.rawValue)"
        let side = item.isLong ? "观察多" : "观察空"
        let info = "\(stage) · \(zone(item)) · 15m 收 \(PriceFormatter.format(item.lastClose))"
        return Button {
            radar.open(item, store: store)
        } label: {
            VStack(alignment: .leading, spacing: 5) {
                HStack(spacing: 6) {
                    CoinAvatarView(symbol: item.symbol, size: 16)
                    Text(PriceFormatter.shortSymbol(item.symbol)).font(AppFont.subhead()).lineLimit(1)
                    Text(badge).font(AppFont.monoMicro()).foregroundStyle(palette.textSecondary)
                        .padding(.horizontal, 5).padding(.vertical, 2)
                        .background(palette.textMuted.opacity(0.12), in: RoundedRectangle(cornerRadius: 4))
                    if !item.cloudOnly {
                        Text(item.stage == .msbConfirmed ? "待回踩" : item.reviewable ? "酝酿" : "已触发")
                            .font(AppFont.caption()).foregroundStyle(palette.textSecondary)
                    }
                    Spacer(minLength: 0)
                    if priority && item.cloudOnly {
                        Text("无 V3 确认").font(AppFont.caption()).foregroundStyle(palette.textSecondary)
                    } else if !priority && radar.reviewed.contains(item.id) {
                        Text(radar.tracking.contains(item.id) ? "AI 跟踪" : "AI 暂缓")
                            .font(AppFont.caption()).foregroundStyle(radar.tracking.contains(item.id) ? accent : palette.textMuted)
                    }
                    Text(item.reviewable ? side : "回看").font(AppFont.body(.medium))
                        .foregroundStyle(item.isLong ? palette.bull : palette.bear)
                }
                HStack(spacing: 5) {
                    Text(zone(item)).font(AppFont.monoCaption()).lineLimit(1).minimumScaleFactor(0.83)
                        .foregroundStyle(palette.textSecondary)
                    Spacer(minLength: 0)
                    directions(item.clouds)
                }
                if priority {
                    Text("同向 \(item.alignment)/4 · 15m 收 \(PriceFormatter.format(item.lastClose))" +
                         (item.hasGap ? " · FVG" : "") + (item.hasTrendline ? " · 4H 趋势线" : ""))
                        .font(AppFont.caption(.medium)).foregroundStyle(accent)
                }
            }
            .padding(.horizontal, 13).padding(.vertical, 10)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(selected ? accent.opacity(0.10) : hovered == item.id ? palette.rowHoverBg : .clear)
            .overlay(alignment: .leading) { if selected { Rectangle().fill(accent).frame(width: 2) } }
            .overlay(alignment: .bottom) { line }.contentShape(Rectangle())
        }.buttonStyle(.plain).onHover { hovered = $0 ? item.id : nil }
        .help("打开 \(item.period.label) 主图 · \(info)" + (item.score.map { " · \($0) 分" } ?? "") + context(item))
    }
}

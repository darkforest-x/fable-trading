import SwiftUI

// Stitch project 8978791379095391159, screen 02e1d6adb0714d1bb4e3435b3677c7cf
// Reference PNG 8492791ee0cf4f1fa3dbec00e9c1c82c · HTML 653fe0fd6863487aa5f58e3c8ce7e7a9.
struct MarketRadarPanel: View {
    let radar: MarketRadarSession
    let store: WorkspaceStore
    let palette: TerminalPalette
    @State private var hovered: String?
    @State private var showRunning = false
    @State private var showInfo = false

    private var accent: Color { palette.darkChrome ? .cyan : palette.accent }
    private var line: some View { Rectangle().fill(palette.hairline).frame(height: 1) }
    private var pending: [RadarObservation] { radar.rows.filter { $0.reviewable && !radar.picks.contains($0.id) } }
    private var running: [RadarObservation] { radar.rows.filter { !$0.reviewable } }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 7) {
                Image(systemName: "sparkles").foregroundStyle(accent)
                Text("AI 看盘").font(.system(size: 15, weight: .bold))
                Spacer()
                tool("info.circle", "扫描范围与隐私") { showInfo.toggle() }
                    .popover(isPresented: $showInfo) {
                        Text("读取点击时右侧自选的筛选结果。每批按结构阶段、云带方向和 V3 评分排序，最多核对 12 个合约。纽约周一区间未定型时核对 12H 月首周，其余时间核对 1H 周结构。没有 V3 标记时，另列 12H、4H、1H 同向且最近 1H 从外侧触及云带的观察项。箭头表示各周期已收盘的 EMA20/50 方向。\n\n每批最多 6 个未触发候选交给 Codex，只发送匿名特征，消耗当前登录账号额度。最多选 3 个，可全部跳过。已触发仅供回看。")
                            .font(.system(size: 12)).lineSpacing(4).padding(14).frame(width: 296)
                    }
                tool("arrow.clockwise", "重新扫描当前自选") { radar.start(store: store) }
                    .disabled(radar.phase != nil)
                tool("xmark", "关闭 AI 看盘") { radar.close() }
            }
            .padding(.horizontal, 12).frame(height: 41)
            line
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Text("自选初筛  \(radar.queue.count) / \(radar.total)").monospacedDigit()
                    Spacer()
                    if let date = radar.asOf {
                        Text(date, style: .time).monospacedDigit().foregroundStyle(palette.textMuted)
                    }
                }
                GeometryReader { geo in
                    Capsule().fill(palette.hairline).overlay(alignment: .leading) {
                        Capsule().fill(LinearGradient(colors: [accent, palette.bull], startPoint: .leading, endPoint: .trailing))
                            .frame(width: geo.size.width * CGFloat(radar.processed) /
                                CGFloat(max(1, radar.batchEnd)))
                    }
                }.frame(height: 2)
                if let phase = radar.phase {
                    HStack(spacing: 7) {
                        ProgressView().controlSize(.mini)
                        Text(phase).foregroundStyle(accent)
                    }
                } else if radar.processed > 0 {
                    Text("多周期核对 \(radar.processed - radar.missing) · AI 已看 \(radar.reviewed.count) · 优先看 \(radar.picks.count)")
                        .foregroundStyle(palette.textSecondary)
                }
                if radar.building {
                    Text("纽约周一建区间中 · V3 看 12H 月首周").foregroundStyle(palette.textSecondary)
                }
                if radar.processed > 0 && radar.total > radar.queue.count {
                    Text("\(radar.total - radar.queue.count) 个自选无快照").foregroundStyle(palette.warn)
                }
                if radar.missing > 0 {
                    Text("\(radar.missing) 个合约数据不足，已跳过").foregroundStyle(palette.warn)
                }
                if let message = radar.message {
                    Text(message).foregroundStyle(palette.warn).fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(12).frame(maxWidth: .infinity, alignment: .leading)
            line
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    if !radar.selected.isEmpty {
                        section("Codex 优先复核", radar.selected, highlighted: true)
                    } else if !radar.reviewed.isEmpty {
                        Text("AI 暂无优先复核项").padding(12).foregroundStyle(palette.textSecondary)
                    }
                    if !pending.isEmpty { section("待观察", pending) }
                    if radar.phase == nil && radar.rows.allSatisfy({ !$0.reviewable }) && radar.message == nil {
                        VStack(spacing: 9) {
                            Image(systemName: "scope").font(.system(size: 22)).foregroundStyle(palette.textMuted)
                            Text(radar.missing == radar.processed ? "本批数据不完整" : "本批暂无待确认机会")
                                .font(.system(size: 13, weight: .semibold))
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
            if radar.hasMore && radar.phase == nil {
                Button { radar.nextBatch() } label: {
                    HStack {
                        Text("核对下一批")
                        Spacer()
                        Text("\(radar.processed) / \(radar.queue.count)").monospacedDigit()
                        Image(systemName: "chevron.right")
                    }.padding(.horizontal, 12).frame(height: 34).contentShape(Rectangle())
                }.buttonStyle(.plain).foregroundStyle(accent).accessibilityLabel("核对下一批")
                line
            }
            HStack(spacing: 5) {
                Image(systemName: "lock.shield")
                Text("本地 V3 · 匿名复核 · 不下单")
                Spacer()
                Text("OKX").fontWeight(.medium)
            }.font(.system(size: 11)).foregroundStyle(palette.textMuted).padding(12)
        }
        .font(.system(size: 12))
        .foregroundStyle(palette.textPrimary)
        .frame(width: 304)
        .background(store.glassMode.isTranslucent ? Color.clear : palette.sidebarBg)
    }

    private func tool(_ icon: String, _ title: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: icon).font(.system(size: 13, weight: .medium))
                .frame(width: 21, height: 26).contentShape(Rectangle())
        }.buttonStyle(.plain).foregroundStyle(palette.textSecondary).help(title).accessibilityLabel(title)
    }

    @ViewBuilder private func section(_ title: String, _ items: [RadarObservation], highlighted: Bool = false) -> some View {
        Text("\(title)  \(items.count)").font(.system(size: 12, weight: .semibold))
            .foregroundStyle(highlighted ? accent : palette.textSecondary)
            .padding(.horizontal, 12).frame(maxWidth: .infinity, minHeight: 32, alignment: .leading)
            .background(palette.textMuted.opacity(0.065))
        // A moving row must not keep the pre-review label of its earlier section.
        ForEach(items) { item in
            row(item, priority: highlighted)
                .id((highlighted ? "priority:" : radar.reviewed.contains(item.id) ? "reviewed:" : "local:") + item.id)
        }
    }

    private func row(_ item: RadarObservation, priority: Bool = false) -> some View {
        let selected = store.activeTab.symbol == item.symbol && store.activeTab.period == item.period
        return Button {
            radar.open(item, store: store)
        } label: {
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 6) {
                    Text(PriceFormatter.tabSymbol(item.symbol)).font(.system(size: 13, weight: .semibold))
                        .lineLimit(1).minimumScaleFactor(0.8)
                    Text(item.cloudOnly ? "云带" : item.kind.rawValue).font(.system(size: 11, weight: .medium, design: .monospaced))
                        .padding(.horizontal, 5).padding(.vertical, 2)
                        .background(palette.textMuted.opacity(0.14), in: RoundedRectangle(cornerRadius: 4))
                    Spacer(minLength: 0)
                    Text(item.isLong ? "观察多" : "观察空").foregroundStyle(item.isLong ? palette.bull : palette.bear)
                }
                HStack(spacing: 4) {
                    Text(item.cloudOnly ? "1H 回踩 · 无 V3 入场确认" : "\(item.period.label) · \(item.stage.rawValue)  \(item.score.map { "\($0) 分" } ?? "")")
                        .foregroundStyle(palette.textSecondary)
                    Spacer(minLength: 0)
                    if priority {
                        Text("AI 优先").font(.system(size: 10, weight: .semibold)).foregroundStyle(accent)
                    } else if item.reviewable {
                        Text(radar.reviewed.contains(item.id) ? "已复核" : "本地")
                            .font(.system(size: 10)).foregroundStyle(palette.textMuted)
                    }
                }
                if let low = item.zoneLow, let high = item.zoneHigh {
                    Text("\(item.cloudOnly ? "云带" : item.isLong ? "需求区" : "供给区")  \(PriceFormatter.format(low)) – \(PriceFormatter.format(high))")
                        .monospacedDigit().foregroundStyle(palette.textPrimary)
                } else if let level = item.level {
                    Text("MSB  \(PriceFormatter.format(level))").monospacedDigit()
                }
                HStack(spacing: 9) {
                    ForEach(MarketRadar.periods.indices, id: \.self) { i in
                        let up = item.clouds[i] > 0
                        Text(MarketRadar.periods[i].label + (up ? " ↑" : " ↓"))
                            .foregroundStyle(up ? palette.bull : palette.bear)
                    }
                }.font(.system(size: 11, weight: .medium, design: .monospaced))
                if priority {
                    Text("同向 \(item.alignment)/4 · 15m 收 \(PriceFormatter.format(item.lastClose))" + (item.hasGap ? " · FVG 评分命中" : "") +
                         (item.hasTrendline ? " · 4H 趋势线" : ""))
                        .font(.system(size: 11)).foregroundStyle(accent)
                }
            }
            .padding(.horizontal, 12).padding(.vertical, 11)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(selected ? accent.opacity(0.10) : hovered == item.id ? palette.rowHoverBg : .clear)
            .overlay(alignment: .leading) { if selected { Rectangle().fill(accent).frame(width: 2) } }
            .overlay(alignment: .bottom) { line }.contentShape(Rectangle())
        }.buttonStyle(.plain).onHover { hovered = $0 ? item.id : nil }
        .help("打开 \(item.period.label) 主图 · 最近 15m 收盘 \(PriceFormatter.format(item.lastClose))")
    }
}

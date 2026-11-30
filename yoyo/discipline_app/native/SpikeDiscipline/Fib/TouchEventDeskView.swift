import SwiftUI

/// Event facts stay separate from strategy simulation/account bookkeeping.
struct TouchEventDeskView: View {
    let route: TouchEventRoute
    let snapshot: TouchEventEnvelope?
    let loading: Bool
    let error: String?
    let onBack: () -> Void
    @State private var showAccounts = false

    private var event: TouchEvent? { snapshot?.event }
    private var processing: TouchEventProcessing? { snapshot?.processing }

    var body: some View {
        VStack(spacing: 0) {
            header
            ScrollView {
                VStack(alignment: .leading, spacing: 9) {
                    eventCard
                    strategyCard
                }
                .padding(.horizontal, 12)
                .padding(.top, 10)
                .padding(.bottom, 14)
            }
            .scrollIndicators(.hidden)
        }
        .background(ChartPalette.hex(0x101319), in: RoundedRectangle(cornerRadius: 22, style: .continuous))
        .overlay(alignment: .top) {
            Capsule().fill(Color.white.opacity(0.24)).frame(width: 42, height: 4).offset(y: 7)
                .accessibilityHidden(true)
        }
        .overlay(RoundedRectangle(cornerRadius: 22, style: .continuous).strokeBorder(Color.white.opacity(0.12), lineWidth: 1))
    }

    private var header: some View {
        HStack(spacing: 10) {
            Button(action: onBack) {
                Label("返回触价", systemImage: "chevron.left")
                    .font(.system(size: 14, weight: .semibold))
                    .foregroundStyle(ChartPalette.hex(0x69B4FF))
                    .padding(.vertical, 7)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("返回触价列表")
            Spacer(minLength: 4)
            Text(route.source == .week ? "周一事件" : "月首周事件")
                .font(.system(size: 14, weight: .bold))
                .foregroundStyle(.white)
            Text("只读")
                .font(.system(size: 11, weight: .bold))
                .foregroundStyle(ChartPalette.hex(0x0A84FF))
                .padding(.horizontal, 8).padding(.vertical, 4)
                .background(ChartPalette.hex(0x0A84FF).opacity(0.14), in: Capsule())
        }
        .padding(.horizontal, 15)
        .padding(.top, 19)
        .padding(.bottom, 8)
    }

    private var eventCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            cardTitle("事件摘要", trailing: route.source == .week ? "周一 · \(route.period)" : "月首周 · \(route.period)")
            if loading && event == nil {
                HStack(spacing: 8) { ProgressView().tint(.white); Text("正在读取事件与历史行情…") }
                    .font(.system(size: 13, weight: .medium)).foregroundStyle(secondary)
                    .frame(maxWidth: .infinity, alignment: .leading).padding(.vertical, 12)
            } else if let error, event == nil {
                Label(error, systemImage: "exclamationmark.triangle")
                    .font(.system(size: 13, weight: .medium)).foregroundStyle(ChartPalette.hex(0xFFB454))
                    .fixedSize(horizontal: false, vertical: true).padding(.vertical, 8)
            } else if let event {
                summaryRow("触价时间 · 北京", value: fullTime(event.candleMs), tint: blue)
                summaryRow("事件来源", value: provenance(event.source), tint: secondary)
                summaryRow("合约", value: event.symbol, tint: .white)
                summaryRow("触价方向 / 价位", value: "\(MonthTouchStyle.edge(event.side)) · \(Fmt.price(event.level))", tint: event.side == .upper ? ChartPalette.hex(0xF43F5E) : ChartPalette.hex(0x10B981))
                if let observed = event.observedMs, observed != event.candleMs {
                    summaryRow("监控观察时间 · 北京", value: fullTime(observed), tint: secondary)
                }
                Rectangle().fill(Color.white.opacity(0.09)).frame(height: 1).padding(.vertical, 1)
                Text("触价后收回")
                    .font(.system(size: 11, weight: .bold)).foregroundStyle(secondary)
                ForEach(["1H", "4H", "12H"], id: \.self) { timeframe in
                    reclaimRow(timeframe, reclaim: event.reclaims?[timeframe])
                }
            }
        }
        .padding(12)
        .background(ChartPalette.hex(0x0C0F14), in: RoundedRectangle(cornerRadius: 14, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).strokeBorder(Color.white.opacity(0.08), lineWidth: 1))
    }

    @ViewBuilder private var strategyCard: some View {
        if route.source == .month {
            VStack(alignment: .leading, spacing: 8) {
                cardTitle("本次策略处理", trailing: "不适用")
                Text("月首周事件只展示市场触价与回收情况，不关联周一策略模拟账户。")
                    .font(.system(size: 13, weight: .medium)).foregroundStyle(secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(12)
            .background(ChartPalette.hex(0x0C0F14), in: RoundedRectangle(cornerRadius: 14, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).strokeBorder(Color.white.opacity(0.08), lineWidth: 1))
        } else {
            weeklyStrategyCard
        }
    }

    private var weeklyStrategyCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            cardTitle("本次策略处理", trailing: "模拟账户 · 只读")
            if let processing {
                HStack(spacing: 8) {
                    Text(processingLabel(processing.status))
                        .font(.system(size: 12, weight: .bold)).foregroundStyle(statusColor(processing.status))
                    Spacer(minLength: 0)
                    Text("评分 · \(processing.score.map { String(format: "%.2f", $0) } ?? "—")")
                        .font(.system(size: 12, weight: .semibold, design: .monospaced)).foregroundStyle(.white)
                }
                if let basis = processing.scoreBasis {
                    Text("评分口径 · \(basis == "touch_close" ? "触价收盘评分" : "触价前评分")\(processing.preTouchScore.map { " · 触价前 \(String(format: "%.2f", $0))" } ?? "")")
                        .font(.system(size: 11, weight: .medium)).foregroundStyle(secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                accountSummary(processing.accounts)
                DisclosureGroup(isExpanded: $showAccounts) {
                    VStack(spacing: 0) {
                        ForEach(processing.accounts) { account in
                            accountRow(account)
                            if account.id != processing.accounts.last?.id {
                                Rectangle().fill(Color.white.opacity(0.07)).frame(height: 1)
                            }
                        }
                    }
                    .padding(.top, 7)
                } label: {
                    Text("查看各策略账户处理 · \(processing.accounts.count)")
                        .font(.system(size: 12, weight: .semibold)).foregroundStyle(blue)
                }
                .tint(secondary)
            } else if loading {
                HStack(spacing: 8) { ProgressView().tint(.white); Text("正在读取策略账本状态…") }
                    .font(.system(size: 13)).foregroundStyle(secondary)
            } else {
                Text(error ?? "策略处理状态暂不可用")
                    .font(.system(size: 13, weight: .medium)).foregroundStyle(ChartPalette.hex(0xFFB454))
            }
            Text("只读显示模拟账本结果；触价事件本身不代表账户成交或实盘订单。")
                .font(.system(size: 10, weight: .medium)).foregroundStyle(secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(12)
        .background(ChartPalette.hex(0x0C0F14), in: RoundedRectangle(cornerRadius: 14, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).strokeBorder(Color.white.opacity(0.08), lineWidth: 1))
    }

    private func accountSummary(_ accounts: [TouchEventAccount]) -> some View {
        let funded = accounts.filter { $0.status == "funded" }.count
        let shadow = accounts.filter { $0.status == "shadow" }.count
        let pending = accounts.filter { $0.status == "pending_fill" }.count
        let missing = accounts.filter { $0.status == "no_record" }.count
        return VStack(alignment: .leading, spacing: 3) {
            Text("策略账户范围 · \(accounts.count) 个")
                .font(.system(size: 11, weight: .bold)).foregroundStyle(.white)
            Text("资金记录 \(funded) · 影子 \(shadow) · 待成交 \(pending) · 无记录 \(missing)")
                .font(.system(size: 11, weight: .medium, design: .monospaced)).foregroundStyle(secondary)
                .fixedSize(horizontal: false, vertical: true)
            if missing > 0 {
                Text("无记录项已计入，不表示策略通过或账户成交。")
                    .font(.system(size: 10, weight: .medium)).foregroundStyle(ChartPalette.hex(0x8C96A5))
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(9)
        .background(Color.white.opacity(0.035), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
    }

    private func accountRow(_ account: TouchEventAccount) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack(spacing: 8) {
                Text(account.track).font(.system(size: 12, weight: .semibold, design: .monospaced)).foregroundStyle(.white)
                    .lineLimit(1).minimumScaleFactor(0.75)
                Spacer(minLength: 4)
                Text(accountLabel(account.status)).font(.system(size: 11, weight: .bold)).foregroundStyle(statusColor(account.status))
                if let url = account.webReplayURL {
                    Link(destination: url) {
                        Label("回放", systemImage: "arrow.up.right.square")
                            .font(.system(size: 10, weight: .bold)).foregroundStyle(blue)
                    }
                    .accessibilityLabel("在网页打开 \(account.track) 本次策略回放")
                }
            }
            if let note = account.note, !note.isEmpty {
                Text(note).font(.system(size: 10, weight: .medium)).foregroundStyle(secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.vertical, 7)
    }

    private func cardTitle(_ title: String, trailing: String) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Text(title).font(.system(size: 14, weight: .bold)).foregroundStyle(.white)
            Spacer(minLength: 6)
            Text(trailing).font(.system(size: 10, weight: .semibold)).foregroundStyle(blue).lineLimit(1)
        }
    }

    private func summaryRow(_ title: String, value: String, tint: Color) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 12) {
            Text(title).font(.system(size: 11, weight: .medium)).foregroundStyle(secondary).frame(width: 116, alignment: .leading)
            Text(value).font(.system(size: 12, weight: .semibold, design: .monospaced)).foregroundStyle(tint)
                .lineLimit(2).minimumScaleFactor(0.78)
            Spacer(minLength: 0)
        }
    }

    private func reclaimRow(_ timeframe: String, reclaim: TouchEventReclaim?) -> some View {
        HStack(spacing: 8) {
            Text(timeframe).font(.system(size: 11, weight: .bold, design: .monospaced)).foregroundStyle(.white).frame(width: 32, alignment: .leading)
            Text(reclaimStatus(reclaim?.status)).font(.system(size: 11, weight: .semibold)).foregroundStyle(statusColor(reclaim?.status ?? "unavailable"))
            Spacer(minLength: 4)
            if let close = reclaim?.close {
                Text("收盘 \(Fmt.price(close))")
                    .font(.system(size: 10, weight: .medium, design: .monospaced)).foregroundStyle(secondary)
            }
            if let closeMs = reclaim?.closeMs {
                Text(Fmt.clock(closeMs)).font(.system(size: 10, weight: .medium, design: .monospaced)).foregroundStyle(secondary)
            }
        }
        .padding(.vertical, 2)
    }

    private var blue: Color { ChartPalette.hex(0x0A84FF) }
    private var secondary: Color { ChartPalette.hex(0x8C96A5) }

    private func provenance(_ value: String?) -> String {
        switch value { case "live": "实时监控"; case "history": "历史补录"; default: "事件记录" }
    }

    private func fullTime(_ ms: Double) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "zh_CN")
        formatter.timeZone = TimeZone(identifier: "Asia/Shanghai")
        formatter.dateFormat = "yyyy-MM-dd HH:mm"
        return formatter.string(from: Date(timeIntervalSince1970: ms / 1000))
    }

    private func reclaimStatus(_ value: String?) -> String {
        switch value {
        case "reclaimed": "已收回"
        case "not_reclaimed": "未收回"
        case "pending": "等待收盘"
        case "unavailable": "行情暂不可用"
        case .none: "暂无记录"
        default: value ?? "暂无记录"
        }
    }

    private func processingLabel(_ value: String) -> String {
        switch value {
        case "recorded": "已记录"
        case "pending_score": "等待评分"
        case "excluded": "已排除"
        case "feature_error": "评分失败"
        case "no_record": "无策略记录"
        case "identity_mismatch": "事件身份不匹配"
        case "not_applicable": "不适用"
        default: "未知状态 · \(value)"
        }
    }

    private func accountLabel(_ value: String) -> String {
        switch value {
        case "funded": "资金账户有记录"
        case "shadow": "影子记录"
        case "pending_fill": "等待成交确认"
        case "no_record": "无记录"
        default: value
        }
    }

    private func statusColor(_ value: String) -> Color {
        switch value {
        case "recorded", "funded", "reclaimed": ChartPalette.hex(0x10B981)
        case "pending_score", "pending", "pending_fill", "shadow": ChartPalette.hex(0x0A84FF)
        case "excluded", "feature_error", "no_record", "not_reclaimed", "identity_mismatch": ChartPalette.hex(0xF43F5E)
        default: secondary
        }
    }
}

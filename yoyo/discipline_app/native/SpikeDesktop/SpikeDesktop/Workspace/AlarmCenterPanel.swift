import AppKit
import SwiftUI

extension SignalSidebar {
    // MARK: - Alarms Panel (Unified Strategy Rules + Custom Condition/Price Alerts + Trigger Feed)

    var alarmsPanel: some View {
        let configuredPrice = store.priceAlerts.filter(\.isConfigured)
        let triggeredPrice = store.priceAlerts.filter { $0.status == "triggered" }
        let isLocalMode = store.usesLocalPriceAlerts
        let eligibleRules = isLocalMode
            ? store.alertRules.filter { LocalSignalAlertEngine.isLocallySupported(ruleId: $0.id) }
            : store.alertRules
        let enabledRuleCount = eligibleRules.filter(\.enabled).count
        let totalRuleCount = eligibleRules.count
        let customAndPriceCount = store.customConditionAlerts.count + configuredPrice.count
        let visibleBatches = store.visibleAlertBatches
        let triggerTotal: Int = {
            if !store.alertTriggerLogs.isEmpty {
                return store.alertTriggerLogs.count
            }
            return visibleBatches.count
        }()

        return VStack(spacing: 0) {
            // Top Underline Tabs (short non-truncating labels + numeric badges) + Clear History + "+" Button
            HStack(spacing: 2) {
                alarmTabPill(0, title: "策略", badge: "\(enabledRuleCount)/\(totalRuleCount)")
                alarmTabPill(1, title: "单币", badge: "\(customAndPriceCount)")
                alarmTabPill(2, title: "记录", badge: "\(triggerTotal)")
                Spacer(minLength: 2)
                if alarmSubTab == 2 && triggerTotal > 0 {
                    Menu {
                        Button("清空全部历史消息", role: .destructive) {
                            Task { await store.clearAlertTriggerHistory(category: "all") }
                        }
                        if alarmTriggerFilter != "all" {
                            let catTitle: String = {
                                switch alarmTriggerFilter {
                                case "fanshen": return "勾叉 ✓×"
                                case "order_v3": return "做单 V3"
                                case "spike": return "全市场共振"
                                case "other": return "策略/价格"
                                default: return "当前分类"
                                }
                            }()
                            Button("仅清空「\(catTitle)」", role: .destructive) {
                                Task { await store.clearAlertTriggerHistory(category: alarmTriggerFilter) }
                            }
                        }
                        Divider()
                        Button("仅保留近 24 小时") {
                            Task { await store.clearAlertTriggerHistory(category: "all", keepHours: 24) }
                        }
                    } label: {
                        Image(systemName: "trash")
                            .font(.system(size: 11.5, weight: .regular))
                            .foregroundStyle(palette.textSecondary)
                            .frame(width: 24, height: 24)
                            .background(palette.rowHoverBg)
                            .clipShape(RoundedRectangle(cornerRadius: 5))
                    }
                    .menuStyle(.borderlessButton)
                    .menuIndicator(.hidden)
                    .fixedSize()
                    .help("清空报警历史消息")
                }
                Button {
                    let targetMode: AlertCreatorMode = (alarmSubTab == 1 && store.customConditionAlerts.isEmpty && !configuredPrice.isEmpty) ? .price : (alarmSubTab == 1 ? .price : .condition)
                    withAnimation(.spring(response: 0.22, dampingFraction: 0.88)) {
                        store.openPriceAlertCreator(symbol: store.activeTab.symbol, price: nil, mode: targetMode)
                    }
                } label: {
                    Image(systemName: "plus")
                        .font(.system(size: 12.5, weight: .semibold))
                        .foregroundStyle(palette.textPrimary)
                        .frame(width: 24, height: 24)
                        .background(palette.rowHoverBg)
                        .clipShape(RoundedRectangle(cornerRadius: 5))
                }
                .buttonStyle(.plain)
                .help("添加价格涨跌破或条件信号报警 (⌥A)")
            }
            .padding(.horizontal, 10)
            .frame(height: 38)
            .animation(AppMotion.snappy, value: alarmSubTab)
            .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline).frame(height: 1) }

            if alarmSubTab == 0 {
                strategyRulesTabView
                globalAlarmFooterBar
            } else if alarmSubTab == 1 {
                customAndPriceTabView(configuredPrice: configuredPrice, triggeredPrice: triggeredPrice)
            } else {
                triggerHistoryTabView
            }
        }
    }

    /// Global market-wide resonance alarm control footer (mirrors web bell panel: SSE status + sound toggle + 1-click test).
    var globalAlarmFooterBar: some View {
        let ga = store.globalSpikeAlarm
        let isLive = (ga.streamState == .live)
        return HStack(spacing: 6) {
            Circle()
                .fill(isLive ? palette.bull : palette.warn)
                .frame(width: 6, height: 6)

            Text(!ga.hasAnyActiveAlert ? "全局报警 · \(ga.streamState.label)" : "全局报警中 (\(ga.totalActiveCount))")
                .font(.system(size: 10.5, weight: !ga.hasAnyActiveAlert ? .medium : .semibold))
                .foregroundStyle(!ga.hasAnyActiveAlert ? palette.textSecondary : palette.bear)
                .lineLimit(1)
                .onTapGesture {
                    if ga.hasAnyActiveAlert {
                        withAnimation(AppMotion.sheet) { ga.restore() }
                    } else if !isLive {
                        ga.reconnect()
                    }
                }

            Spacer(minLength: 4)

            Button {
                ga.toggleSound()
            } label: {
                Image(systemName: ga.soundEnabled ? "speaker.wave.2.fill" : "speaker.slash")
                    .font(.system(size: 11, weight: .medium))
                    .foregroundStyle(ga.soundEnabled ? palette.accent : palette.textMuted)
                    .frame(width: 24, height: 22)
                    .background(ga.soundEnabled ? palette.accentSoft : palette.rowHoverBg)
                    .clipShape(RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous))
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help(ga.soundEnabled ? "全局报警提示音已开启（点击静音）" : "全局报警提示音已静音（点击开启）")

            Menu {
                Button("测试全屏 LIVE 开仓报警") {
                    ga.triggerTestLiveOpenAlert(from: store.paperTracks)
                }
                Button("测试全屏全市场共振报警") {
                    Task { await ga.triggerTestAlert() }
                }
            } label: {
                HStack(spacing: 3) {
                    Text(ga.testPending ? "发送中…" : "测试全屏")
                        .font(.system(size: 10, weight: .semibold))
                    Image(systemName: "chevron.up.chevron.down")
                        .font(.system(size: 7.5, weight: .bold))
                }
                .foregroundStyle(palette.textPrimary)
                .padding(.horizontal, 8)
                .padding(.vertical, 3.5)
                .background(palette.rowHoverBg)
                .overlay(RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous).stroke(palette.hairline, lineWidth: 0.8))
                .clipShape(RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous))
            }
            .menuStyle(.borderlessButton)
            .menuIndicator(.hidden)
            .fixedSize()
            .disabled(ga.testPending)
            .help("本地预览全屏报警与动画（不推 TG/Bark）")
        }
        .padding(.horizontal, 12)
        .frame(height: 36)
        .background(palette.titlebarBg.opacity(0.65))
        .overlay(alignment: .top) { Rectangle().fill(palette.hairline).frame(height: 1) }
    }

    // MARK: Tab 0 - Built-in Strategy & Signal Switches (Progressive Disclosure Accordion)

    var strategyRulesTabView: some View {
        let groups: [(String, String)] = [
            ("signal", "技术信号"),
            ("level", "关键位与共振"),
            ("paper", "模拟盘推送"),
        ]
        let isLocalMode = store.usesLocalPriceAlerts
        let anyVisible = store.alertRules.contains { rule in
            !onlyShowEnabledRules || (rule.enabled && (!isLocalMode || LocalSignalAlertEngine.isLocallySupported(ruleId: rule.id)))
        }

        return VStack(spacing: 0) {
            // Clean single-line channel status strip + "仅看已开" filter pill
            HStack(spacing: 6) {
                Circle()
                    .fill((isLocalMode || store.connectionStatus.isHealthy) ? palette.bull : palette.warn)
                    .frame(width: 6, height: 6)
                if isLocalMode {
                    let chLabel: String = {
                        var chs: [String] = []
                        if store.notificationProfile.customBarkEnabled { chs.append("Bark ✓") }
                        if store.notificationProfile.customTelegramEnabled { chs.append("TG ✓") }
                        return chs.isEmpty ? "本机监控 · 系统通知" : "本机监控 · \(chs.joined(separator: " · "))"
                    }()
                    Text(chLabel)
                        .font(.system(size: 10, weight: .medium))
                        .foregroundStyle(palette.textSecondary)
                        .lineLimit(1)
                } else {
                    let tgTxt = store.alertChannels.telegramConfigured ? "TG ✓" : "TG —"
                    let bkTxt = store.alertChannels.barkConfigured ? "Bark ✓" : "Bark —"
                    Text("24h 运行 · \(tgTxt) · \(bkTxt)")
                        .font(.system(size: 10, weight: .medium))
                        .foregroundStyle(palette.textSecondary)
                        .lineLimit(1)
                }
                Spacer(minLength: 4)
                Button {
                    withAnimation(.easeOut(duration: 0.15)) {
                        onlyShowEnabledRules.toggle()
                    }
                } label: {
                    HStack(spacing: 4) {
                        Circle()
                            .fill(onlyShowEnabledRules ? palette.accent : palette.textMuted.opacity(0.45))
                            .frame(width: 5, height: 5)
                        Text("仅看已开")
                            .font(.system(size: 10, weight: onlyShowEnabledRules ? .semibold : .medium))
                            .foregroundStyle(onlyShowEnabledRules ? palette.accent : palette.textSecondary)
                    }
                    .padding(.horizontal, 7.5)
                    .padding(.vertical, 3)
                    .background(onlyShowEnabledRules ? palette.accent.opacity(0.12) : palette.rowHoverBg)
                    .overlay(
                        Capsule().stroke(onlyShowEnabledRules ? palette.accent.opacity(0.45) : palette.hairline, lineWidth: 0.8)
                    )
                    .clipShape(Capsule())
                }
                .buttonStyle(.plain)
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 6)
            .background(palette.titlebarBg.opacity(0.55))
            .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline.opacity(0.7)).frame(height: 1) }

            ScrollView {
                LazyVStack(alignment: .leading, spacing: 0) {
                    if !anyVisible {
                        VStack(spacing: 8) {
                            Text("当前没有已开启的策略报警")
                                .font(.system(size: 11.5, weight: .medium))
                                .foregroundStyle(palette.textSecondary)
                            Button("显示全部策略") {
                                withAnimation(.easeOut(duration: 0.15)) { onlyShowEnabledRules = false }
                            }
                            .buttonStyle(.plain)
                            .font(.system(size: 10.5, weight: .semibold))
                            .foregroundStyle(palette.accent)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 4.5)
                            .background(palette.accent.opacity(0.12))
                            .clipShape(RoundedRectangle(cornerRadius: 5))
                        }
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 36)
                    } else {
                        ForEach(groups, id: \.0) { groupKey, groupTitle in
                            let allInGroup = store.alertRules.filter { $0.group == groupKey }
                            let eligibleInGroup = isLocalMode
                                ? allInGroup.filter { LocalSignalAlertEngine.isLocallySupported(ruleId: $0.id) }
                                : allInGroup
                            let visibleItems = onlyShowEnabledRules
                                ? eligibleInGroup.filter(\.enabled)
                                : eligibleInGroup
                            if !visibleItems.isEmpty {
                                let onCount = eligibleInGroup.filter(\.enabled).count
                                HStack {
                                    Text(groupTitle)
                                        .font(.system(size: 10.5, weight: .semibold))
                                        .foregroundStyle(palette.textMuted)
                                    Spacer()
                                    Text("\(onCount)/\(eligibleInGroup.count) 开")
                                        .font(.system(size: 9.5, weight: .medium, design: .monospaced))
                                        .foregroundStyle(onCount > 0 ? palette.accent : palette.textMuted)
                                        .padding(.horizontal, 6.5)
                                        .padding(.vertical, 1.5)
                                        .background(onCount > 0 ? palette.accent.opacity(0.10) : palette.rowHoverBg)
                                        .clipShape(Capsule())
                                }
                                .padding(.horizontal, 12)
                                .padding(.top, 11)
                                .padding(.bottom, 5)

                                ForEach(visibleItems) { rule in
                                    StrategyRuleAccordionRow(
                                        rule: rule,
                                        isExpanded: expandedRuleId == rule.id,
                                        isLocalMode: isLocalMode,
                                        palette: palette,
                                        onToggleExpand: {
                                            withAnimation(.easeOut(duration: 0.16)) {
                                                expandedRuleId = (expandedRuleId == rule.id) ? nil : rule.id
                                            }
                                        },
                                        onUpdate: { enabled, params in
                                            Task { await store.updateAlertRule(ruleId: rule.id, enabled: enabled, params: params) }
                                        },
                                        onSyncWatchlistAndUpdate: { params in
                                            Task {
                                                await store.syncWatchlistToBackend(force: true)
                                                await store.updateAlertRule(ruleId: rule.id, params: params)
                                            }
                                        }
                                    )
                                }
                            }
                        }
                    }
                }
                .padding(.bottom, 12)
            }
        }
    }

    // MARK: Tab 1 - Custom Condition Alerts + Single-Symbol Price Alerts

    func customAndPriceTabView(configuredPrice: [PriceAlertItem], triggeredPrice: [PriceAlertItem]) -> some View {
        let conds = store.customConditionAlerts
        return ScrollView {
            LazyVStack(alignment: .leading, spacing: 0) {
                if conds.isEmpty && configuredPrice.isEmpty && triggeredPrice.isEmpty {
                    VStack(spacing: 8) {
                        Image(systemName: "bell.badge")
                            .font(.system(size: 20, weight: .light))
                            .foregroundStyle(palette.textMuted)
                        Text("暂无单币或自定义条件报警")
                            .font(.system(size: 12, weight: .medium))
                            .foregroundStyle(palette.textSecondary)
                        Text("点右上角「+」可为任意币种或自选列表添加价格报警、1H/4H 勾叉信号或趋势线报警")
                            .font(.system(size: 10.5))
                            .foregroundStyle(palette.textMuted)
                            .multilineTextAlignment(.center)
                            .padding(.horizontal, 18)
                        HStack(spacing: 8) {
                            Button("+ 添加价格报警") {
                                store.openPriceAlertCreator(symbol: store.activeTab.symbol, price: nil, mode: .price)
                            }
                            .buttonStyle(.plain)
                            .font(.system(size: 10.5, weight: .semibold))
                            .foregroundStyle(palette.warn)
                            .padding(.horizontal, 9)
                            .padding(.vertical, 4.5)
                            .background(palette.warn.opacity(0.12))
                            .clipShape(RoundedRectangle(cornerRadius: 4))

                            Button("+ 添加条件报警") {
                                store.openPriceAlertCreator(symbol: store.activeTab.symbol, price: nil, mode: .condition)
                            }
                            .buttonStyle(.plain)
                            .font(.system(size: 10.5, weight: .semibold))
                            .foregroundStyle(palette.accent)
                            .padding(.horizontal, 9)
                            .padding(.vertical, 4.5)
                            .background(palette.accent.opacity(0.12))
                            .clipShape(RoundedRectangle(cornerRadius: 4))
                        }
                        .padding(.top, 4)
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 34)
                } else {
                    if !conds.isEmpty {
                        sectionLabel("条件信号报警 (\(conds.count))")
                        ForEach(conds) { item in
                            customConditionRow(item)
                        }
                    }
                    if !configuredPrice.isEmpty {
                        sectionLabel("价格涨跌破 (\(configuredPrice.count))")
                        ForEach(configuredPrice) { item in
                            priceAlertRow(item)
                        }
                    }
                    if !triggeredPrice.isEmpty {
                        sectionLabel("已触发价格报警 (\(triggeredPrice.count))")
                        ForEach(triggeredPrice) { item in
                            priceAlertRow(item)
                        }
                    }
                }
            }
        }
    }

    func customConditionRow(_ item: CustomConditionAlertItem) -> some View {
        HStack(spacing: 7) {
            Button {
                let firstTf = item.timeframes.first.flatMap { CandlePeriod(rawValue: $0) }
                if item.kind == "order_v3" && !store.activeTab.overlayConfig.showOrderSignalV3 {
                    store.activeTab.overlayConfig.showOrderSignalV3 = true
                    store.activeTab.recomputeIndicators()
                }
                if item.targetScope == "symbol", !item.symbol.isEmpty {
                    store.activeTab.setSymbol(item.symbol, period: firstTf)
                } else if let firstTf {
                    store.activeTab.setSymbol(store.activeTab.symbol, period: firstTf)
                }
            } label: {
                HStack(spacing: 7) {
                    if item.targetScope == "symbol", !item.symbol.isEmpty {
                        CoinAvatarView(symbol: item.symbol, size: 17)
                    } else {
                        Image(systemName: item.targetScope == "watchlist" ? "star.circle.fill" : "globe")
                            .font(.system(size: 14))
                            .foregroundStyle(palette.accent)
                            .frame(width: 17, height: 17)
                    }

                    VStack(alignment: .leading, spacing: 2) {
                        HStack(spacing: 4) {
                            Text(item.scopeDisplayText)
                                .font(.system(size: 11.5, weight: .semibold))
                                .foregroundStyle(item.enabled ? palette.textPrimary : palette.textMuted)
                            Text(item.timeframes.joined(separator: "/"))
                                .font(.system(size: 9.5, weight: .bold, design: .monospaced))
                                .foregroundStyle(palette.accent)
                                .padding(.horizontal, 4.5)
                                .padding(.vertical, 1)
                                .background(palette.accent.opacity(0.13))
                                .clipShape(RoundedRectangle(cornerRadius: 3))
                        }

                        let detailParts: [String] = {
                            var arr = [item.kindLabel]
                            if item.kind == "fanshen" { arr.append(item.boundaryLabel) }
                            if item.kind == "order_v3", !item.effectiveSignalsLabel.isEmpty {
                                arr.append(item.effectiveSignalsLabel)
                            }
                            if item.direction != "both" { arr.append(item.directionLabel) }
                            if !item.note.isEmpty { arr.append(item.note) }
                            return arr
                        }()
                        Text(detailParts.joined(separator: " · "))
                            .font(.system(size: 9.5))
                            .foregroundStyle(palette.textMuted)
                            .lineLimit(1)
                    }
                    Spacer(minLength: 4)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)

            Toggle("", isOn: Binding(
                get: { item.enabled },
                set: { next in
                    Task { await store.toggleCustomConditionAlert(id: item.id, enabled: next) }
                }
            ))
            .labelsHidden()
            .toggleStyle(.switch)
            .controlSize(.mini)

            Button {
                Task { await store.deleteCustomConditionAlert(id: item.id) }
            } label: {
                Image(systemName: "trash")
                    .font(.system(size: 11))
                    .foregroundStyle(palette.textMuted)
                    .frame(width: 22, height: 22)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help("删除此条件报警")
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 7)
        .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline.opacity(0.45)).frame(height: 1) }
    }

    // MARK: Tab 2 - Unified Trigger History + Market Resonance Batches

    var triggerHistoryTabView: some View {
        let visibleBatches = store.visibleAlertBatches
        let filteredLogs: [AlertTriggerLogItem] = store.alertTriggerLogs.filter { item in
            switch alarmTriggerFilter {
            case "fanshen": return item.category == "fanshen"
            case "order_v3": return item.category == "order_v3"
            case "spike": return item.category == "spike"
            case "other": return item.category != "fanshen" && item.category != "order_v3" && item.category != "spike"
            default: return true
            }
        }

        return VStack(spacing: 0) {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 4) {
                    triggerFilterChip("all", title: "全部")
                    triggerFilterChip("fanshen", title: "勾叉 ✓×")
                    triggerFilterChip("order_v3", title: "做单 V3")
                    triggerFilterChip("spike", title: "全市场共振")
                    triggerFilterChip("other", title: "策略/价格")
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 6)
            }
            .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline.opacity(0.7)).frame(height: 1) }

            ScrollView {
                LazyVStack(alignment: .leading, spacing: 0) {
                    if alarmTriggerFilter == "spike" {
                        if visibleBatches.isEmpty {
                            emptyTriggerPlaceholder("暂无全市场插针共振记录")
                        } else {
                            ForEach(visibleBatches) { batch in
                                marketAlarmTimelineRow(batch)
                            }
                        }
                    } else if !filteredLogs.isEmpty {
                        ForEach(filteredLogs) { log in
                            triggerLogRow(log)
                        }
                        if alarmTriggerFilter == "all" && !visibleBatches.isEmpty {
                            sectionLabel("全市场插针共振批次 (\(visibleBatches.count))")
                            ForEach(visibleBatches.prefix(15)) { batch in
                                marketAlarmTimelineRow(batch)
                            }
                        }
                    } else if alarmTriggerFilter == "all" && !visibleBatches.isEmpty {
                        ForEach(visibleBatches) { batch in
                            marketAlarmTimelineRow(batch)
                        }
                    } else {
                        let emptyText: String = {
                            switch alarmTriggerFilter {
                            case "fanshen": return "暂无已触发的勾叉信号记录"
                            case "order_v3": return "暂无已触发的做单 V3 信号记录"
                            default: return "暂无触发记录"
                            }
                        }()
                        emptyTriggerPlaceholder(emptyText)
                    }
                }
                .padding(.vertical, 2)
            }
        }
    }

    func triggerFilterChip(_ key: String, title: String) -> some View {
        let active = (alarmTriggerFilter == key)
        return Button {
            withAnimation(.easeOut(duration: 0.12)) { alarmTriggerFilter = key }
        } label: {
            Text(title)
                .font(.system(size: 10.5, weight: active ? .semibold : .regular))
                .foregroundStyle(active ? palette.textPrimary : palette.textSecondary)
                .padding(.horizontal, 7.5)
                .padding(.vertical, 3.5)
                .background(active ? palette.controlActiveBg : Color.clear)
                .clipShape(RoundedRectangle(cornerRadius: 4))
        }
        .buttonStyle(.plain)
    }

    func emptyTriggerPlaceholder(_ text: String) -> some View {
        Text(text)
            .font(.system(size: 11))
            .foregroundStyle(palette.textMuted)
            .frame(maxWidth: .infinity)
            .padding(.vertical, 32)
    }

    func triggerLogRow(_ log: AlertTriggerLogItem) -> some View {
        let isLong = (log.direction == "long")
        let isShort = (log.direction == "short")
        let tint = isLong ? palette.bull : (isShort ? palette.bear : palette.accent)

        return Button {
            let targetPeriod = CandlePeriod(rawValue: log.timeframe) ?? store.activeTab.period
            if log.category == "order_v3" && !store.activeTab.overlayConfig.showOrderSignalV3 {
                store.activeTab.overlayConfig.showOrderSignalV3 = true
                store.activeTab.recomputeIndicators()
            }
            store.activeTab.setSymbol(log.symbol, period: targetPeriod, focusTime: log.eventMs / 1000.0)
        } label: {
            HStack(alignment: .top, spacing: 8) {
                CoinAvatarView(symbol: log.symbol, size: 17)
                    .padding(.top, 1)

                VStack(alignment: .leading, spacing: 2.5) {
                    HStack(spacing: 5) {
                        Text(PriceFormatter.shortSymbol(log.symbol))
                            .font(.system(size: 12, weight: .semibold))
                            .foregroundStyle(palette.textPrimary)

                        Text(log.ruleTitle)
                            .font(.system(size: 9.5, weight: .semibold))
                            .foregroundStyle(tint)
                            .padding(.horizontal, 5)
                            .padding(.vertical, 1)
                            .background(tint.opacity(0.13))
                            .clipShape(RoundedRectangle(cornerRadius: 3))
                            .lineLimit(1)

                        Spacer(minLength: 4)

                        Text(PriceFormatter.shanghaiShort(ms: log.eventMs))
                            .font(.system(size: 9.5, design: .monospaced))
                            .foregroundStyle(palette.textMuted)
                    }

                    Text(log.summary)
                        .font(.system(size: 10))
                        .foregroundStyle(palette.textSecondary)
                        .lineLimit(2)
                        .multilineTextAlignment(.leading)
                }
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 7.5)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .overlay(alignment: .bottom) {
            Rectangle().fill(palette.hairline.opacity(0.45)).frame(height: 1).padding(.leading, 12)
        }
        .contextMenu {
            Button("查看图表") {
                let targetPeriod = CandlePeriod(rawValue: log.timeframe) ?? store.activeTab.period
                store.activeTab.setSymbol(log.symbol, period: targetPeriod, focusTime: log.eventMs / 1000.0)
            }
            Divider()
            Button("删除此条记录", role: .destructive) {
                Task { await store.deleteAlertTriggerItem(log) }
            }
        }
    }

    /// Minimal TradingView underline tab with compact non-truncating numeric badge and sliding underline indicator.
    func alarmTabPill(_ index: Int, title: String, badge: String) -> some View {
        let active = (alarmSubTab == index)
        return Button {
            alarmSubTab = index
        } label: {
            HStack(spacing: 4) {
                Text(title)
                    .font(AppFont.caption(active ? .semibold : .medium))
                    .foregroundStyle(active ? palette.accent : palette.textSecondary)
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
                Text(badge)
                    .font(.system(size: 10, weight: .semibold, design: .monospaced))
                    .contentTransition(.numericText())
                    .foregroundStyle(active ? palette.accent : palette.textMuted)
                    .padding(.horizontal, 5)
                    .padding(.vertical, 1.5)
                    .background(active ? palette.accentSoft : palette.rowHoverBg)
                    .clipShape(Capsule())
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
            }
            .padding(.horizontal, 5)
            .frame(height: 38)
            .overlay(alignment: .bottom) {
                if active {
                    Capsule()
                        .fill(palette.accent)
                        .frame(height: 2)
                        .matchedGeometryEffect(id: "alarmSubTabLine", in: alarmTabNS)
                }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(TactileButtonStyle(pressedScale: 0.97))
        .fixedSize(horizontal: true, vertical: false)
    }

    func marketAlarmTimelineRow(_ batch: SpikeAlertBatch) -> some View {
        MarketAlarmBatchRow(batch: batch, palette: palette) { sym, focusSec in
            store.activeTab.setSymbol(sym, period: .m15, focusTime: focusSec)
        }
        .contextMenu {
            Button("删除此条共振记录", role: .destructive) {
                store.dismissAlertBatch(id: batch.id)
            }
        }
    }

    func priceAlertRow(_ item: PriceAlertItem) -> some View {
        let cur = store.marketQuotes[item.symbol]
        let distPct: Double? = cur.flatMap { c in c > 0 ? (item.targetPrice / c - 1) * 100 : nil }
        return HStack(spacing: 6) {
            Button {
                store.activeTab.setSymbol(item.symbol)
            } label: {
                HStack(spacing: 6) {
                    CoinAvatarView(symbol: item.symbol, size: 17)
                    VStack(alignment: .leading, spacing: 1) {
                        HStack(spacing: 4) {
                            Text(PriceFormatter.shortSymbol(item.symbol))
                                .font(.system(size: 12, weight: .medium))
                                .foregroundStyle(item.isPaused ? palette.textMuted : palette.textPrimary)
                            Text(item.isAbove ? "涨破" : "跌破")
                                .font(.system(size: 9, weight: .semibold))
                                .foregroundStyle(item.isAbove ? palette.bull : palette.bear)
                        }
                        if !item.note.isEmpty {
                            Text(item.note)
                                .font(.system(size: 9.5))
                                .foregroundStyle(palette.textMuted)
                                .lineLimit(1)
                        } else {
                            Text(item.isPaused ? "已暂停监控" : PriceFormatter.shanghaiShort(ms: item.triggeredMs ?? item.createdMs))
                                .font(.system(size: 9.5))
                                .monospacedDigit()
                                .foregroundStyle(palette.textMuted)
                        }
                    }
                    Spacer(minLength: 4)
                    VStack(alignment: .trailing, spacing: 1) {
                        Text(PriceFormatter.format(item.targetPrice))
                            .font(.system(size: 11.5, weight: .medium))
                            .monospacedDigit()
                            .foregroundStyle(item.isActive ? palette.warn : palette.textMuted)
                            .lineLimit(1)
                        if item.isActive, let distPct {
                            Text(String(format: "%+.2f%%", distPct))
                                .font(.system(size: 9.5))
                                .monospacedDigit()
                                .foregroundStyle(distPct >= 0 ? palette.bull : palette.bear)
                        } else if item.isPaused {
                            Text("暂停")
                                .font(.system(size: 9.5))
                                .foregroundStyle(palette.textMuted)
                        } else if let tp = item.triggeredPrice {
                            Text("触 \(PriceFormatter.format(tp))")
                                .font(.system(size: 9.5))
                                .monospacedDigit()
                                .foregroundStyle(palette.textMuted)
                        }
                    }
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)

            Toggle("", isOn: Binding(
                get: { item.isActive },
                set: { next in
                    Task { await store.togglePriceAlert(id: item.id, enabled: next) }
                }
            ))
            .labelsHidden()
            .toggleStyle(.switch)
            .controlSize(.mini)
            .help(item.isActive ? "暂停此价格报警" : "启用/重开此价格报警")

            Button {
                Task { await store.deletePriceAlert(id: item.id) }
            } label: {
                Image(systemName: "trash")
                    .font(.system(size: 11))
                    .foregroundStyle(palette.textMuted)
                    .frame(width: 20, height: 22)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help("删除此报警")
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 6)
        .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline.opacity(0.45)).frame(height: 1) }
    }

}

struct MarketAlarmBatchRow: View {
    let batch: SpikeAlertBatch
    let palette: TerminalPalette
    let onSelectSymbol: (String, Double) -> Void

    @State private var isExpanded = false
    @State private var isMoreHovered = false

    var body: some View {
        let isUpper = (batch.side == "upper")
        let tint = isUpper ? palette.bear : palette.bull
        let limit = isExpanded ? batch.symbols.count : min(10, batch.symbols.count)
        let extra = max(0, batch.symbols.count - limit)

        HStack(alignment: .top, spacing: 10) {
            RoundedRectangle(cornerRadius: 1.5)
                .fill(tint)
                .frame(width: 2.5)
                .padding(.vertical, 2)

            VStack(alignment: .leading, spacing: 7) {
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    Text(isUpper ? "上轨插针共振" : "下轨插针共振")
                        .font(.system(size: 12.5, weight: .semibold))
                        .foregroundStyle(palette.textPrimary)

                    Text("\(batch.triggerN ?? batch.n)/\(batch.n)")
                        .font(.system(size: 10, weight: .semibold))
                        .monospacedDigit()
                        .foregroundStyle(tint)
                        .padding(.horizontal, 5)
                        .padding(.vertical, 1.5)
                        .background(tint.opacity(0.14))
                        .clipShape(Capsule())

                    Spacer()

                    Text(PriceFormatter.shanghaiShort(ms: batch.lastMs))
                        .font(.system(size: 10.5))
                        .monospacedDigit()
                        .foregroundStyle(palette.textMuted)
                }

                FlowTagLayout(spacing: 5, lineSpacing: 5) {
                    ForEach(Array(batch.symbols.prefix(limit)), id: \.self) { sym in
                        Button {
                            onSelectSymbol(sym, batch.lastMs / 1000.0)
                        } label: {
                            HStack(spacing: 4) {
                                CoinAvatarView(symbol: sym, size: 13)
                                Text(PriceFormatter.shortSymbol(sym))
                                    .font(.system(size: 10.5, weight: .medium))
                                    .foregroundStyle(palette.textPrimary)
                            }
                            .padding(.horizontal, 7)
                            .padding(.vertical, 3.5)
                            .background(palette.rowHoverBg)
                            .overlay(Capsule().stroke(palette.hairline, lineWidth: 0.8))
                            .clipShape(Capsule())
                            .contentShape(Capsule())
                        }
                        .buttonStyle(.plain)
                    }

                    if batch.symbols.count > 10 {
                        Button {
                            isExpanded.toggle()
                        } label: {
                            Text(extra > 0 ? "+\(extra) 更多" : "收起")
                                .font(.system(size: 10.5, weight: .medium))
                                .foregroundStyle(isMoreHovered ? palette.textPrimary : (extra > 0 ? palette.textSecondary : palette.textMuted))
                                .padding(.horizontal, 7)
                                .padding(.vertical, 3.5)
                                .background(
                                    isMoreHovered
                                        ? (extra > 0 ? palette.accent.opacity(0.18) : palette.rowHoverBg)
                                        : (extra > 0 ? palette.controlActiveBg : Color.clear)
                                )
                                .clipShape(Capsule())
                                .contentShape(Capsule())
                        }
                        .buttonStyle(.plain)
                        .onHover { isMoreHovered = $0 }
                    }
                }
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 10)
        .overlay(alignment: .bottom) {
            Rectangle().fill(palette.hairline.opacity(0.6)).frame(height: 1).padding(.leading, 12)
        }
    }
}

/// Standalone subview for each Alert Center strategy rule so `LazyVStack` never skips
/// re-rendering when `isExpanded` changes.
/// Design provenance: `docs/design/stitch-20261126-alarm-ux-redesign/` (`GEMINI_3_8_FLASH`)
struct StrategyRuleAccordionRow: View {
    let rule: AlertRuleItem
    let isExpanded: Bool
    let isLocalMode: Bool
    let palette: TerminalPalette
    let onToggleExpand: () -> Void
    let onUpdate: (Bool?, AlertRuleParams?) -> Void
    let onSyncWatchlistAndUpdate: (AlertRuleParams) -> Void

    @State private var isHovered = false

    private var isSupportedInCurrentMode: Bool {
        !isLocalMode || LocalSignalAlertEngine.isLocallySupported(ruleId: rule.id)
    }

    private var hasEditableParams: Bool {
        !(rule.options.timeframes ?? []).isEmpty
            || !(rule.options.signals ?? []).isEmpty
            || !(rule.options.minScores ?? []).isEmpty
            || (rule.options.boundaries != nil)
            || (rule.options.scopes != nil)
            || (rule.options.directions != nil)
    }

    private var cleanTitle: String {
        switch rule.id {
        case "fanshen_markers": return "1.618 勾叉信号"
        case "order_signal_v3": return "做单指标 V3.0"
        case "cloud_12h_reclaim": return "12H 云带收回"
        case "tl4h_break_1h": return "4H 趋势线上破"
        case "tl4h_touch": return "4H 趋势线触达"
        case "playbook_v3_retest_15m": return "SPIKE 模型标注 V3.0"
        case "monday_1618_score": return "周一 1.618 高分 (>0.4)"
        case "month_1618_reclaim": return "月首周 1.618 收回"
        case "market_spike_25": return "全市场插针共振 (≥25币)"
        case "paper_monday_live": return "周一 live- 模拟盘"
        case "paper_live_breadth": return "全市场宽度模拟盘"
        case "paper_live_tl4h": return "4H 趋势线模拟盘"
        default: return rule.title
        }
    }

    private var compactSummaryText: String {
        var parts: [String] = []
        if let tfs = rule.params.timeframes, !tfs.isEmpty {
            parts.append(tfs.joined(separator: "·"))
        }
        if let sigs = rule.params.signals, !sigs.isEmpty {
            let shortSigs = sigs.map { sig -> String in
                switch sig {
                case "agg_perfect": return "⭐聚RR≥3"
                case "agg": return "🔥聚全"
                case "spa": return "SPA"
                case "real": return "Real"
                default: return sig
                }
            }
            parts.append(shortSigs.joined(separator: "·"))
        }
        if let b = rule.params.boundary, rule.options.boundaries != nil {
            parts.append(boundaryShortLabel(b))
        }
        if let sc = rule.params.scope, rule.options.scopes != nil {
            if isLocalMode || sc == "watchlist" {
                parts.append(isLocalMode ? "本机自选" : "自选")
            } else {
                let tv = rule.params.minTurnoverMusd ?? 0
                parts.append(tv > 0 ? "全市场≥\(Int(tv))M" : "全市场")
            }
        }
        if let dir = rule.params.direction, rule.options.directions != nil {
            if rule.id == "playbook_v3_retest_15m" {
                parts.append(dir == "long" ? "仅M1-C回踩" : (dir == "short" ? "仅M1-D反抽" : "M1-D反抽·M1-C回踩"))
            } else {
                parts.append(dir == "long" ? "仅多" : (dir == "short" ? "仅空" : "双向"))
            }
        }
        if let ms = rule.params.minScore, ms > 0 {
            parts.append("≥\(ms)分")
        }
        if !parts.isEmpty {
            return parts.joined(separator: " | ")
        }
        switch rule.id {
        case "monday_1618_score": return "触及周一 1.618 且 5m 收盘评分 > 0.4"
        case "month_1618_reclaim": return "1H 收盘收回月首周 1.618 内侧"
        case "market_spike_25": return "5m 内 ≥25 币同向首次触周一 1.618"
        case "paper_monday_live": return "live-allin3 / live-wick 开仓推送"
        case "paper_live_breadth": return "31–62 币下轨宽度 · SOL 模拟开平仓"
        case "paper_live_tl4h": return "成交额 ≥5M · L3 趋势线模拟开平仓"
        default: return rule.conditionSummary
        }
    }

    private var rightMetaText: String? {
        if !isSupportedInCurrentMode { return nil }
        if !rule.enabled { return "已暂停" }
        if let lastMs = rule.lastTriggeredMs, lastMs > 0 {
            let hhmm = shortClock(ms: lastMs)
            if let cnt = rule.triggerCount, cnt > 0 {
                return "\(hhmm) · \(cnt)次"
            }
            return hhmm
        }
        return nil
    }

    var body: some View {
        let showExpanded = isExpanded && isSupportedInCurrentMode
        return VStack(alignment: .leading, spacing: 0) {
            // Compact 2-line header row (tap anywhere except toggle to expand/collapse)
            HStack(alignment: .center, spacing: 8) {
                Button {
                    if isSupportedInCurrentMode { onToggleExpand() }
                } label: {
                    VStack(alignment: .leading, spacing: 3) {
                        HStack(spacing: 6) {
                            Circle()
                                .fill((rule.enabled && isSupportedInCurrentMode) ? palette.bull : palette.textMuted.opacity(0.32))
                                .frame(width: 5.5, height: 5.5)

                            Text(cleanTitle)
                                .font(.system(size: 12, weight: (rule.enabled && isSupportedInCurrentMode) || showExpanded ? .semibold : .medium))
                                .foregroundStyle((rule.enabled && isSupportedInCurrentMode) || showExpanded ? palette.textPrimary : palette.textMuted)
                                .lineLimit(1)

                            if isSupportedInCurrentMode {
                                Image(systemName: showExpanded ? "chevron.up" : "chevron.right")
                                    .font(.system(size: 8.5, weight: .semibold))
                                    .foregroundStyle(showExpanded ? palette.accent : palette.textMuted.opacity(hasEditableParams ? 0.85 : 0.45))
                            }

                            Spacer(minLength: 2)
                        }

                        if !showExpanded {
                            HStack(spacing: 6) {
                                Text(compactSummaryText)
                                    .font(.system(size: 10))
                                    .foregroundStyle((rule.enabled && isSupportedInCurrentMode) ? palette.textSecondary : palette.textMuted.opacity(0.75))
                                    .lineLimit(1)
                                    .truncationMode(.tail)
                                Spacer(minLength: 4)
                                if let meta = rightMetaText {
                                    Text(meta)
                                        .font(.system(size: 9.5, design: .monospaced))
                                        .foregroundStyle(palette.textMuted.opacity(rule.enabled ? 0.9 : 0.65))
                                        .lineLimit(1)
                                }
                            }
                            .padding(.leading, 11.5)
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)

                Toggle("", isOn: Binding(
                    get: { rule.enabled },
                    set: { next in onUpdate(next, nil) }
                ))
                .labelsHidden()
                .toggleStyle(.switch)
                .controlSize(.mini)
            }
            .padding(.horizontal, showExpanded ? 10 : 12)
            .padding(.vertical, showExpanded ? 8 : 8.5)

            // Expanded accordion configuration drawer (aligned 2-column form, zero misaligned native Menu!)
            if showExpanded {
                VStack(alignment: .leading, spacing: 8) {
                    if let allTfs = rule.options.timeframes, !allTfs.isEmpty {
                        formRow("周期") {
                            timeframeGrid(allTfs)
                        }
                    }

                    if let allSigs = rule.options.signals, !allSigs.isEmpty {
                        formRow("档位") {
                            orderV3SignalsGrid(allSigs)
                        }
                    }

                    if rule.options.boundaries != nil {
                        let curB = rule.params.boundary ?? "week_1618"
                        formRow("边界") {
                            segmentedChoices(
                                items: [
                                    ("week_1618", "周1.618"),
                                    ("month_1618", "月1.618"),
                                    ("monday_hl", "周一高低"),
                                ],
                                selected: curB
                            ) { next in
                                var p = rule.params; p.boundary = next
                                onUpdate(nil, p)
                            }
                        }
                    }

                    if rule.options.directions != nil {
                        let curDir = rule.params.direction ?? "both"
                        let dirItems: [(String, String)] = (rule.id == "playbook_v3_retest_15m")
                            ? [("both", "M1-D & M1-C"), ("short", "仅Supply"), ("long", "仅Demand")]
                            : [("both", "双向"), ("long", "仅多"), ("short", "仅空")]
                        formRow("方向") {
                            segmentedChoices(
                                items: dirItems,
                                selected: curDir
                            ) { next in
                                var p = rule.params; p.direction = next
                                onUpdate(nil, p)
                            }
                        }
                    }

                    if let scorePresets = rule.options.minScores, !scorePresets.isEmpty {
                        let curMs = rule.params.minScore ?? 0
                        formRow("评分") {
                            HStack(spacing: 3) {
                                ForEach(scorePresets, id: \.self) { val in
                                    let isSel = (curMs == val)
                                    let lbl = val <= 0 ? "不限" : "≥\(val)"
                                    Button {
                                        var p = rule.params; p.minScore = val
                                        onUpdate(nil, p)
                                    } label: {
                                        Text(lbl)
                                            .font(.system(size: 10, weight: isSel ? .semibold : .medium, design: .monospaced))
                                            .foregroundStyle(isSel ? .white : palette.textSecondary)
                                            .frame(maxWidth: .infinity)
                                            .padding(.vertical, 4.5)
                                            .background(isSel ? palette.accent : Color.clear)
                                            .clipShape(RoundedRectangle(cornerRadius: 4))
                                            .contentShape(Rectangle())
                                    }
                                    .buttonStyle(.plain)
                                }
                            }
                            .padding(2)
                            .background(palette.darkChrome ? Color.white.opacity(0.06) : Color.black.opacity(0.045))
                            .clipShape(RoundedRectangle(cornerRadius: 6))
                        }
                    }

                    if let allowedScopes = rule.options.scopes, !allowedScopes.isEmpty {
                        let curScope = isLocalMode ? "watchlist" : (rule.params.scope ?? allowedScopes.first ?? "all")
                        formRow("范围") {
                            if isLocalMode || allowedScopes == ["watchlist"] {
                                HStack(spacing: 5) {
                                    Image(systemName: "star.fill")
                                        .font(.system(size: 9))
                                        .foregroundStyle(palette.bear)
                                    Text(isLocalMode ? "自选列表 Top50（本机独立计算）" : "自选列表 Top50")
                                        .font(AppFont.micro(.medium))
                                        .foregroundStyle(palette.textPrimary)
                                    Spacer()
                                }
                                .padding(.horizontal, 8)
                                .padding(.vertical, 5)
                                .background(palette.controlSurfaceBg)
                                .overlay(RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous).stroke(palette.hairline, lineWidth: 0.9))
                                .clipShape(RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous))
                            } else {
                                segmentedChoices(
                                    items: [
                                        ("all", "全市场"),
                                        ("watchlist", "自选列表"),
                                    ],
                                    selected: curScope
                                ) { next in
                                    var p = rule.params; p.scope = next
                                    if next == "watchlist" {
                                        onSyncWatchlistAndUpdate(p)
                                    } else {
                                        onUpdate(nil, p)
                                    }
                                }
                            }
                        }

                        if !isLocalMode && curScope == "all", let presets = rule.options.turnoverPresets, !presets.isEmpty {
                            let curTv = rule.params.minTurnoverMusd ?? 0.0
                            formRow("门槛") {
                                HStack(spacing: 3) {
                                    ForEach(presets, id: \.self) { val in
                                        let isSel = abs(curTv - val) < 0.01
                                        let lbl = val <= 0 ? "不限" : "≥\(Int(val))M"
                                        Button {
                                            var p = rule.params; p.minTurnoverMusd = val
                                            onUpdate(nil, p)
                                        } label: {
                                            Text(lbl)
                                                .font(.system(size: 10, weight: isSel ? .semibold : .medium, design: .monospaced))
                                                .foregroundStyle(isSel ? .white : palette.textSecondary)
                                                .frame(maxWidth: .infinity)
                                                .padding(.vertical, 4.5)
                                                .background(isSel ? palette.accent : Color.clear)
                                                .clipShape(RoundedRectangle(cornerRadius: 4))
                                                .contentShape(Rectangle())
                                        }
                                        .buttonStyle(.plain)
                                    }
                                }
                                .padding(2)
                                .background(palette.darkChrome ? Color.white.opacity(0.06) : Color.black.opacity(0.045))
                                .clipShape(RoundedRectangle(cornerRadius: 6))
                            }
                        }
                    }

                    // Subtle explanation box (progressive disclosure — hidden when collapsed)
                    HStack(alignment: .top, spacing: 5) {
                        Image(systemName: "info.circle")
                            .font(.system(size: 10))
                            .foregroundStyle(palette.accent.opacity(0.85))
                            .padding(.top, 1)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(isLocalMode ? "\(rule.conditionSummary)（本机实时计算，打开应用期间持续生效）" : rule.conditionSummary)
                                .font(.system(size: 10))
                                .foregroundStyle(palette.textSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                                .lineSpacing(1.5)
                            if let lastMs = rule.lastTriggeredMs, lastMs > 0 {
                                let cntTxt = (rule.triggerCount ?? 0) > 0 ? " · 累计 \(rule.triggerCount!) 次" : ""
                                Text("最近触发 \(PriceFormatter.shanghaiShort(ms: lastMs))\(cntTxt)")
                                    .font(.system(size: 9.5, design: .monospaced))
                                    .foregroundStyle(palette.textMuted)
                            }
                        }
                    }
                    .padding(.horizontal, 8)
                    .padding(.vertical, 6)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(palette.accent.opacity(palette.darkChrome ? 0.10 : 0.06))
                    .overlay(RoundedRectangle(cornerRadius: 6).stroke(palette.accent.opacity(palette.darkChrome ? 0.22 : 0.14), lineWidth: 0.8))
                    .clipShape(RoundedRectangle(cornerRadius: 6))
                }
                .padding(.horizontal, 10)
                .padding(.bottom, 10)
            }
        }
        .background(showExpanded ? expandedCardBg : (isHovered ? palette.rowHoverBg.opacity(0.65) : Color.clear))
        .overlay(alignment: .leading) {
            if showExpanded {
                Rectangle()
                    .fill(palette.accent)
                    .frame(width: 2.5)
            }
        }
        .overlay(
            RoundedRectangle(cornerRadius: showExpanded ? AppRadius.card : 0, style: .continuous)
                .stroke(showExpanded ? palette.accent.opacity(palette.darkChrome ? 0.38 : 0.28) : Color.clear, lineWidth: 1)
        )
        .clipShape(RoundedRectangle(cornerRadius: showExpanded ? AppRadius.card : 0, style: .continuous))
        .padding(.horizontal, showExpanded ? 8 : 0)
        .padding(.vertical, showExpanded ? 4 : 0)
        .overlay(alignment: .bottom) {
            if !showExpanded {
                Rectangle()
                    .fill(palette.hairline.opacity(0.55))
                    .frame(height: 1)
                    .padding(.leading, 22)
            }
        }
        .onHover { isHovered = $0 }
    }

    private var expandedCardBg: Color {
        palette.cardElevatedBg
    }

    @ViewBuilder
    private func formRow<Content: View>(_ label: String, @ViewBuilder content: () -> Content) -> some View {
        HStack(alignment: .center, spacing: 8) {
            Text(label)
                .font(.system(size: 10.5, weight: .medium))
                .foregroundStyle(palette.textMuted)
                .frame(width: 28, alignment: .leading)
            content()
                .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    @ViewBuilder
    private func timeframeGrid(_ allTfs: [String]) -> some View {
        let selectedTfs = Set(rule.params.timeframes ?? [])
        let cols = allTfs.count > 4 ? 3 : allTfs.count
        let gridCols = Array(repeating: GridItem(.flexible(), spacing: 4), count: max(1, cols))
        LazyVGrid(columns: gridCols, spacing: 4) {
            ForEach(allTfs, id: \.self) { tf in
                let isSel = selectedTfs.contains(tf)
                Button {
                    var next = selectedTfs
                    if isSel {
                        guard next.count > 1 else { return }
                        next.remove(tf)
                    } else {
                        next.insert(tf)
                    }
                    var p = rule.params
                    p.timeframes = allTfs.filter { next.contains($0) }
                    onUpdate(nil, p)
                } label: {
                    HStack(spacing: 3) {
                        if isSel {
                            Image(systemName: "checkmark")
                                .font(.system(size: 8, weight: .bold))
                        }
                        Text(tf)
                            .font(.system(size: 10, weight: isSel ? .semibold : .medium, design: .monospaced))
                    }
                    .foregroundStyle(isSel ? .white : palette.textSecondary)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 4.5)
                    .background(isSel ? palette.accent : (palette.darkChrome ? Color.white.opacity(0.06) : Color.white))
                    .overlay(
                        RoundedRectangle(cornerRadius: 4.5)
                            .stroke(isSel ? Color.clear : palette.hairline, lineWidth: 0.8)
                    )
                    .clipShape(RoundedRectangle(cornerRadius: 4.5))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
        }
    }

    @ViewBuilder
    private func orderV3SignalsGrid(_ allSigs: [String]) -> some View {
        let selectedSigs = Set(rule.params.signals ?? [])
        let gridCols = [GridItem(.flexible(), spacing: 5), GridItem(.flexible(), spacing: 5)]
        LazyVGrid(columns: gridCols, spacing: 5) {
            ForEach(allSigs, id: \.self) { sig in
                let isSel = selectedSigs.contains(sig)
                let tint = tierColor(sig)
                Button {
                    var next = selectedSigs
                    if isSel {
                        guard next.count > 1 else { return }
                        next.remove(sig)
                    } else {
                        next.insert(sig)
                    }
                    var p = rule.params
                    p.signals = allSigs.filter { next.contains($0) }
                    onUpdate(nil, p)
                } label: {
                    HStack(spacing: 4) {
                        Text(OrderV3SignalTier.shortLabel(sig))
                            .font(.system(size: 10, weight: isSel ? .semibold : .medium))
                            .foregroundStyle(isSel ? (palette.darkChrome ? tint : tint.opacity(0.95)) : palette.textSecondary)
                            .lineLimit(1)
                        Spacer(minLength: 2)
                        if isSel {
                            Image(systemName: "checkmark")
                                .font(.system(size: 8.5, weight: .bold))
                                .foregroundStyle(tint)
                        }
                    }
                    .padding(.horizontal, 7)
                    .padding(.vertical, 5)
                    .background(isSel ? tint.opacity(palette.darkChrome ? 0.18 : 0.13) : (palette.darkChrome ? Color.white.opacity(0.05) : Color.white))
                    .overlay(
                        RoundedRectangle(cornerRadius: 5)
                            .stroke(isSel ? tint.opacity(palette.darkChrome ? 0.55 : 0.45) : palette.hairline, lineWidth: 0.9)
                    )
                    .clipShape(RoundedRectangle(cornerRadius: 5))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
        }
    }

    @ViewBuilder
    private func segmentedChoices(items: [(String, String)], selected: String, onSelect: @escaping (String) -> Void) -> some View {
        SlidingSegmentedControl(items: items, selected: selected, palette: palette, onSelect: onSelect)
    }

    private func boundaryShortLabel(_ key: String) -> String {
        switch key {
        case "month_1618": return "月1.618外"
        case "monday_hl": return "周一高低外"
        default: return "周1.618外"
        }
    }

    private func tierColor(_ key: String) -> Color {
        palette.orderV3TierColor(key)
    }

    private func shortClock(ms: Double) -> String {
        let full = PriceFormatter.shanghaiShort(ms: ms)
        if let space = full.lastIndex(of: " ") {
            return String(full[full.index(after: space)...])
        }
        return full
    }
}

private struct SlidingSegmentedControl: View {
    let items: [(String, String)]
    let selected: String
    let palette: TerminalPalette
    let onSelect: (String) -> Void

    @Namespace private var segNS

    var body: some View {
        HStack(spacing: 3) {
            ForEach(items, id: \.0) { key, title in
                let isSel = (selected == key)
                Button {
                    withAnimation(AppMotion.snappy) {
                        onSelect(key)
                    }
                } label: {
                    Text(title)
                        .font(AppFont.micro(isSel ? .semibold : .medium))
                        .foregroundStyle(isSel ? .white : palette.textSecondary)
                        .lineLimit(1)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 4.5)
                        .background {
                            if isSel {
                                RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous)
                                    .fill(palette.accent)
                                    .matchedGeometryEffect(id: "segPill", in: segNS)
                            }
                        }
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
        }
        .padding(2)
        .background(palette.controlTrackBg)
        .clipShape(RoundedRectangle(cornerRadius: AppRadius.card, style: .continuous))
    }
}

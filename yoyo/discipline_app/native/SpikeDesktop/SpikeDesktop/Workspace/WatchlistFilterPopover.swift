import SwiftUI

/// Minimalist macOS translucent popover for multi-criteria Watchlist screening.
/// Keeps the default 34px TradingView Watchlist 100% uncluttered when idle.
struct WatchlistFilterPopover: View {
    var store: WorkspaceStore
    let palette: TerminalPalette
    var onClose: () -> Void

    var body: some View {
        let matched = store.filteredWatchlist.count
        let total = store.watchlistUniverseCount
        let f = store.watchlistFilter

        VStack(alignment: .leading, spacing: 12) {
            headerRow(matched: matched, total: total, isActive: f.isActive)

            marketScopeSection
            Divider().overlay(palette.hairline)

            cloudSection
            Divider().overlay(palette.hairline)

            trendlineSection
            Divider().overlay(palette.hairline)

            mondayReclaimSection
            Divider().overlay(palette.hairline)

            playbookModelSection

            footerRow
        }
        .padding(14)
        .frame(width: 332)
        .background(palette.chromeBg)
        .onAppear {
            store.scheduleVisibleFeedRefreshIfStale(minStaleSeconds: 10.0)
        }
    }

    // MARK: - Header

    private func headerRow(matched: Int, total: Int, isActive: Bool) -> some View {
        HStack(spacing: 6) {
            Image(systemName: "line.3.horizontal.decrease")
                .font(.system(size: 11.5, weight: .semibold))
                .foregroundStyle(isActive ? palette.accent : palette.textSecondary)
            Text("Watchlist 筛选")
                .font(AppFont.subhead(.semibold))
                .foregroundStyle(palette.textPrimary)

            Text("\(matched)/\(total)")
                .font(.system(size: 10, weight: .semibold, design: .monospaced))
                .monospacedDigit()
                .foregroundStyle(isActive ? palette.accent : palette.textMuted)
                .padding(.horizontal, 6)
                .padding(.vertical, 2)
                .background(isActive ? palette.accentSoft : palette.rowHoverBg)
                .clipShape(Capsule())

            Spacer()

            if isActive {
                Button("重置") {
                    withAnimation(AppMotion.snappy) {
                        store.watchlistFilter.reset()
                    }
                }
                .buttonStyle(TactileButtonStyle())
                .font(AppFont.micro(.semibold))
                .foregroundStyle(palette.accent)
                .padding(.horizontal, 7)
                .padding(.vertical, 3)
                .background(palette.accentSoft)
                .clipShape(RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous))
            }

            Button {
                onClose()
            } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 9.5, weight: .semibold))
                    .foregroundStyle(palette.textSecondary)
                    .frame(width: 21, height: 21)
                    .background(palette.subtleHoverBg)
                    .clipShape(Circle())
            }
            .buttonStyle(TactileButtonStyle())
        }
    }

    // MARK: - 1. Market Scope (Hide US Stocks)

    private var marketScopeSection: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text("市场范围")
                    .font(AppFont.caption(.semibold))
                    .foregroundStyle(palette.textSecondary)
                Spacer()
                Text("过滤美股/盘前合约")
                    .font(.system(size: 9.5))
                    .foregroundStyle(palette.textMuted)
            }

            HStack(spacing: 3) {
                ForEach(WatchlistMarketScope.allCases) { scope in
                    let active = (store.watchlistFilter.marketScope == scope)
                    segmentedPill(
                        title: scope.label,
                        active: active,
                        tint: palette.accent
                    ) {
                        withAnimation(AppMotion.snappy) {
                            store.watchlistFilter.marketScope = scope
                        }
                    }
                }
            }
            .padding(2.5)
            .background(palette.controlTrackBg)
            .clipShape(RoundedRectangle(cornerRadius: AppRadius.card, style: .continuous))
        }
    }

    // MARK: - 2. Cloud Direction (EMA20/50 on 12H / 4H / 1H)

    private var cloudSection: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 6) {
                Text("云带方向")
                    .font(AppFont.caption(.semibold))
                    .foregroundStyle(palette.textSecondary)
                Text("EMA20/50")
                    .font(.system(size: 9.5, design: .monospaced))
                    .foregroundStyle(palette.textMuted)
                Spacer()
                HStack(spacing: 3) {
                    ForEach(WatchlistCloudTimeframe.allCases) { tf in
                        let active = (store.watchlistFilter.cloudTimeframe == tf)
                        microTimeframePill(title: tf.label, active: active) {
                            withAnimation(AppMotion.snappy) {
                                store.watchlistFilter.cloudTimeframe = tf
                            }
                        }
                    }
                }
            }

            HStack(spacing: 3) {
                ForEach(WatchlistCloudDirection.allCases) { dir in
                    let active = (store.watchlistFilter.cloudDirection == dir)
                    let tint: Color = {
                        switch dir {
                        case .any: return palette.textPrimary
                        case .bull: return palette.bull
                        case .bear: return palette.bear
                        }
                    }()
                    segmentedPill(
                        title: dir.label,
                        dotColor: dir == .any ? nil : tint,
                        active: active,
                        tint: tint
                    ) {
                        withAnimation(AppMotion.snappy) {
                            store.watchlistFilter.cloudDirection = dir
                        }
                    }
                }
            }
            .padding(2.5)
            .background(palette.controlTrackBg)
            .clipShape(RoundedRectangle(cornerRadius: AppRadius.card, style: .continuous))
        }
    }

    // MARK: - 3. 4H Trendline Position + Sink No-Trendline

    private var trendlineSection: some View {
        VStack(alignment: .leading, spacing: 7) {
            HStack {
                Text("4H 趋势线位置")
                    .font(AppFont.caption(.semibold))
                    .foregroundStyle(palette.textSecondary)
                Spacer()
                if let activeTL = store.screenerCoverage?.trendlinesActive {
                    Text("\(activeTL) 币有线")
                        .font(.system(size: 9.5, design: .monospaced))
                        .foregroundStyle(palette.textMuted)
                }
            }

            HStack(spacing: 3) {
                ForEach(WatchlistTrendlinePosition.allCases) { pos in
                    let active = (store.watchlistFilter.trendlinePosition == pos)
                    let tint: Color = {
                        switch pos {
                        case .any: return palette.textPrimary
                        case .above: return palette.bull
                        case .below: return palette.warn
                        }
                    }()
                    segmentedPill(
                        title: pos.label,
                        active: active,
                        tint: tint
                    ) {
                        withAnimation(AppMotion.snappy) {
                            store.watchlistFilter.trendlinePosition = pos
                        }
                    }
                }
            }
            .padding(2.5)
            .background(palette.controlTrackBg)
            .clipShape(RoundedRectangle(cornerRadius: AppRadius.card, style: .continuous))

            HStack(spacing: 6) {
                Text("无趋势线的排在后面")
                    .font(.system(size: 10.5, weight: .medium))
                    .foregroundStyle(palette.textSecondary)
                Spacer()
                Toggle("", isOn: Binding(
                    get: { store.watchlistFilter.sinkNoTrendline },
                    set: { next in
                        withAnimation(AppMotion.snappy) {
                            store.watchlistFilter.sinkNoTrendline = next
                        }
                    }
                ))
                .labelsHidden()
                .toggleStyle(.switch)
                .controlSize(.mini)
                .tint(palette.accent)
            }
        }
    }

    // MARK: - 4. Monday 1.618 Recent Touch & Reclaim

    private var mondayReclaimSection: some View {
        let enabled = (store.watchlistFilter.mondayReclaim != .any)
        return VStack(alignment: .leading, spacing: 7) {
            HStack {
                Text("周一 1.618 触价收回")
                    .font(AppFont.caption(.semibold))
                    .foregroundStyle(palette.textSecondary)
                Spacer()
                if let cnt = store.screenerCoverage?.mondayTouches {
                    Text("近3天 \(cnt) 次")
                        .font(.system(size: 9.5, design: .monospaced))
                        .foregroundStyle(palette.textMuted)
                }
            }

            HStack(spacing: 3) {
                ForEach(WatchlistMondayReclaimFilter.allCases) { mode in
                    let active = (store.watchlistFilter.mondayReclaim == mode)
                    let tint: Color = {
                        switch mode {
                        case .any: return palette.textPrimary
                        case .reclaimed: return palette.accent
                        case .upperReclaimed: return palette.bear
                        case .lowerReclaimed: return palette.bull
                        }
                    }()
                    segmentedPill(
                        title: mode.label,
                        active: active,
                        tint: tint
                    ) {
                        withAnimation(AppMotion.snappy) {
                            store.watchlistFilter.mondayReclaim = mode
                        }
                    }
                }
            }
            .padding(2.5)
            .background(palette.controlTrackBg)
            .clipShape(RoundedRectangle(cornerRadius: AppRadius.card, style: .continuous))

            HStack(spacing: 8) {
                HStack(spacing: 3) {
                    Text("窗口")
                        .font(.system(size: 10))
                        .foregroundStyle(palette.textMuted)
                    ForEach([1, 2, 3], id: \.self) { d in
                        let active = (store.watchlistFilter.mondayReclaimDays == d)
                        microTimeframePill(title: "\(d)D", active: active, muted: !enabled) {
                            withAnimation(AppMotion.snappy) {
                                store.watchlistFilter.mondayReclaimDays = d
                                if store.watchlistFilter.mondayReclaim == .any {
                                    store.watchlistFilter.mondayReclaim = .reclaimed
                                }
                            }
                        }
                    }
                }

                Spacer(minLength: 4)

                HStack(spacing: 3) {
                    Text("收回")
                        .font(.system(size: 10))
                        .foregroundStyle(palette.textMuted)
                    ForEach(WatchlistCloudTimeframe.allCases) { tf in
                        let active = (store.watchlistFilter.mondayReclaimTf == tf)
                        microTimeframePill(title: tf.label, active: active, muted: !enabled) {
                            withAnimation(AppMotion.snappy) {
                                store.watchlistFilter.mondayReclaimTf = tf
                                if store.watchlistFilter.mondayReclaim == .any {
                                    store.watchlistFilter.mondayReclaim = .reclaimed
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // MARK: - 5. SPIKE Playbook V3.0 Model Filter (Chinese multi-criteria)

    private var playbookModelSection: some View {
        let f = store.watchlistFilter
        let enabled = f.isPlaybookActive
        let summaryModels: [WatchlistPlaybookModelFilter] = [.any, .anyModel, .longAll, .shortAll]
        let specificModels: [WatchlistPlaybookModelFilter] = [.m1a, .m1b, .m1c, .m1d]
        let extraModels: [WatchlistPlaybookModelFilter] = [.m4a, .m2a, .m2d]

        return VStack(alignment: .leading, spacing: 7) {
            HStack {
                Text("SPIKE 模型标注 V3.0")
                    .font(AppFont.caption(.semibold))
                    .foregroundStyle(palette.textSecondary)
                Spacer()
                if let cnt = store.screenerCoverage?.playbookV3 {
                    Text("\(cnt) 币活跃")
                        .font(.system(size: 9.5, design: .monospaced))
                        .foregroundStyle(cnt > 0 ? palette.accent : palette.textMuted)
                }
            }

            // Row 1: Broad direction / any model
            HStack(spacing: 3) {
                ForEach(summaryModels) { mode in
                    let active = (f.playbookModel == mode)
                    let tint: Color = {
                        switch mode {
                        case .any: return palette.textPrimary
                        case .anyModel: return palette.accent
                        case .longAll: return palette.bull
                        case .shortAll: return palette.bear
                        default: return palette.accent
                        }
                    }()
                    segmentedPill(title: mode.label, active: active, tint: tint) {
                        withAnimation(AppMotion.snappy) {
                            store.watchlistFilter.playbookModel = mode
                            if mode == .any {
                                store.watchlistFilter.playbookStage = .any
                                store.watchlistFilter.playbookMinScore = 0
                            }
                        }
                    }
                }
            }
            .padding(2.5)
            .background(palette.controlTrackBg)
            .clipShape(RoundedRectangle(cornerRadius: AppRadius.card, style: .continuous))

            // Row 2: Specific M1-A / M1-B / M1-C / M1-D quick selector
            HStack(spacing: 4) {
                ForEach(specificModels) { mode in
                    let active = (f.playbookModel == mode)
                    let isLong = (mode == .m1a || mode == .m1c)
                    let tint = isLong ? palette.bull : palette.bear
                    Button {
                        withAnimation(AppMotion.snappy) {
                            store.watchlistFilter.playbookModel = active ? .any : mode
                        }
                    } label: {
                        Text(mode.label)
                            .font(.system(size: 10, weight: active ? .semibold : .medium))
                            .foregroundStyle(active ? tint : palette.textSecondary)
                            .lineLimit(1)
                            .minimumScaleFactor(0.85)
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 4.5)
                            .background(active ? tint.opacity(palette.darkChrome ? 0.18 : 0.13) : palette.rowHoverBg.opacity(0.6))
                            .overlay(
                                RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous)
                                    .stroke(active ? tint.opacity(0.50) : palette.hairline.opacity(0.55), lineWidth: 0.75)
                            )
                            .clipShape(RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous))
                    }
                    .buttonStyle(.plain)
                }
            }

            // Row 2b: M4-A / M2-A / M2-D trendline & flush-leader quick selector
            HStack(spacing: 4) {
                ForEach(extraModels) { mode in
                    let active = (f.playbookModel == mode)
                    let tint: Color = {
                        switch mode {
                        case .m4a: return palette.warn
                        case .m2a: return palette.accent
                        case .m2d: return palette.bear
                        default: return palette.accent
                        }
                    }()
                    Button {
                        withAnimation(AppMotion.snappy) {
                            store.watchlistFilter.playbookModel = active ? .any : mode
                        }
                    } label: {
                        Text(mode.label)
                            .font(.system(size: 10, weight: active ? .semibold : .medium))
                            .foregroundStyle(active ? tint : palette.textSecondary)
                            .lineLimit(1)
                            .minimumScaleFactor(0.85)
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 4.5)
                            .background(active ? tint.opacity(palette.darkChrome ? 0.18 : 0.13) : palette.rowHoverBg.opacity(0.6))
                            .overlay(
                                RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous)
                                    .stroke(active ? tint.opacity(0.50) : palette.hairline.opacity(0.55), lineWidth: 0.75)
                            )
                            .clipShape(RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous))
                    }
                    .buttonStyle(.plain)
                }
            }

            // Row 3: Real-time model stage (扫破监控中 / 待反抽回踩 / 已触发运行)
            HStack(spacing: 3) {
                ForEach(WatchlistPlaybookStageFilter.allCases) { st in
                    let active = (f.playbookStage == st)
                    let tint: Color = {
                        switch st {
                        case .any: return palette.textPrimary
                        case .watching: return palette.warn
                        case .msbWait: return palette.accent
                        case .triggered: return palette.bull
                        }
                    }()
                    segmentedPill(title: st.label, active: active, tint: tint) {
                        withAnimation(AppMotion.snappy) {
                            store.watchlistFilter.playbookStage = st
                            if st != .any && store.watchlistFilter.playbookModel == .any {
                                store.watchlistFilter.playbookModel = .anyModel
                            }
                        }
                    }
                }
            }
            .padding(2.5)
            .background(palette.controlTrackBg)
            .clipShape(RoundedRectangle(cornerRadius: AppRadius.card, style: .continuous))

            // Row 4: Minimum score tier
            HStack(spacing: 4) {
                Text("最低评分")
                    .font(.system(size: 10))
                    .foregroundStyle(palette.textMuted)
                Spacer()
                ForEach([(0, "不限"), (60, "≥60"), (70, "≥70"), (85, "≥85")], id: \.0) { sc, lbl in
                    let active = (f.playbookMinScore == sc)
                    microTimeframePill(title: lbl, active: active, muted: !enabled && sc == 0) {
                        withAnimation(AppMotion.snappy) {
                            store.watchlistFilter.playbookMinScore = sc
                            if sc > 0 && store.watchlistFilter.playbookModel == .any {
                                store.watchlistFilter.playbookModel = .anyModel
                            }
                        }
                    }
                }
            }
        }
    }

    // MARK: - Footer

    private var footerRow: some View {
        HStack(spacing: 6) {
            let hasBackendData = !store.screenerItems.isEmpty
            Circle()
                .fill(hasBackendData ? palette.bull : palette.warn)
                .frame(width: 5.5, height: 5.5)
            if hasBackendData {
                Text("云带与趋势线已实时联动 · 线上/线下默认距线由近到远")
                    .font(.system(size: 9.5))
                    .foregroundStyle(palette.textMuted)
                    .lineLimit(1)
            } else {
                Text("正在同步全市场筛选快照（隐藏美股已就绪）")
                    .font(.system(size: 9.5))
                    .foregroundStyle(palette.textMuted)
                    .lineLimit(1)
            }
        }
        .padding(.top, 2)
    }

    // MARK: - Reusable Micro Controls

    private func segmentedPill(
        title: String,
        dotColor: Color? = nil,
        active: Bool,
        tint: Color,
        action: @escaping () -> Void
    ) -> some View {
        let isNeutral = (tint == palette.textPrimary)
        return Button(action: action) {
            HStack(spacing: 4) {
                if let dotColor {
                    Circle()
                        .fill(dotColor)
                        .frame(width: 5.5, height: 5.5)
                }
                Text(title)
                    .font(.system(size: 10.5, weight: active ? .semibold : .medium))
                    .foregroundStyle(active ? (isNeutral ? palette.textPrimary : tint) : palette.textSecondary)
                    .lineLimit(1)
            }
            .frame(maxWidth: .infinity)
            .padding(.vertical, 4.5)
            .background {
                if active {
                    RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous)
                        .fill(isNeutral ? palette.controlActiveBg : tint.opacity(palette.darkChrome ? 0.18 : 0.13))
                        .overlay(
                            RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous)
                                .stroke(isNeutral ? palette.hairline : tint.opacity(0.45), lineWidth: 0.8)
                        )
                }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    private func microTimeframePill(
        title: String,
        active: Bool,
        muted: Bool = false,
        action: @escaping () -> Void
    ) -> some View {
        Button(action: action) {
            Text(title)
                .font(.system(size: 9.5, weight: active ? .semibold : .medium, design: .monospaced))
                .foregroundStyle(
                    active
                        ? (muted ? palette.textSecondary : palette.accent)
                        : palette.textMuted
                )
                .padding(.horizontal, 6)
                .padding(.vertical, 2.5)
                .background(
                    active
                        ? (muted ? palette.rowHoverBg : palette.accentSoft)
                        : palette.rowHoverBg.opacity(0.55)
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 4, style: .continuous)
                        .stroke(active && !muted ? palette.accent.opacity(0.45) : palette.hairline.opacity(0.6), lineWidth: 0.7)
                )
                .clipShape(RoundedRectangle(cornerRadius: 4, style: .continuous))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }
}

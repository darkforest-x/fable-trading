import SwiftUI

/// Read-only SPIKE V7.0 Curated Multi-Symbol Market Radar Panel.
/// Implemented against Stitch design screen `projects/8978791379095391159/screens/39482d5e0cf447d994ea00e49e4c5a85`,
/// enhanced with live SL/target lifecycle filtering (never showing stopped-out dead setups as live entries)
/// and same-4H cross-symbol Beta crowding warning.
struct PlaybookV7RadarPanel: View {
    @Bindable var store: WorkspaceStore
    let palette: TerminalPalette
    @Namespace private var modeNS
    @Environment(\.appDensity) private var density

    private var hits: [PlaybookV7ScanHit] {
        store.filteredV7ScanHits
    }

    private var swingCount: Int {
        store.v7ActiveCount(for: .swing1H)
    }

    private var sniperCount: Int {
        store.v7ActiveCount(for: .sniper5m)
    }

    private var isScanningCurrent: Bool {
        store.v7Scanning && store.v7ScanningMode == store.v7ScanMode
    }

    private var crowdingNotice: String? {
        PlaybookV7MarketScanner.crowdingWarning(for: store.v7HitsByMode[store.v7ScanMode] ?? [])
    }

    var body: some View {
        VStack(spacing: 0) {
            modeSegmentedHeader
            directionAndLifecycleStrip
            if isScanningCurrent && store.v7ScanTotal > 0 {
                scanProgressBar
            }
            if let warn = crowdingNotice {
                crowdingBanner(warn)
            }
            Divider()
                .overlay(palette.hairline)

            if hits.isEmpty {
                emptyOrScanningView
            } else {
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(spacing: 0) {
                            ForEach(hits) { hit in
                                PlaybookV7RadarRow(
                                    hit: hit,
                                    palette: palette,
                                    selected: store.v7SelectedHitId == hit.id,
                                    livePrice: store.rawQuotesSnapshot[hit.symbol] ?? store.okxTickers[hit.symbol]?.last ?? hit.lastPrice,
                                    changePct: store.okxTickers[hit.symbol]?.change24hPct ?? hit.change24hPct,
                                    onSelect: { store.selectV7ScanHit(hit) }
                                )
                                .id(hit.id)
                                .contextMenu {
                                    SignalSidebar(store: store, palette: palette).unifiedRowContextMenu(
                                        symbol: hit.symbol,
                                        price: store.rawQuotesSnapshot[hit.symbol] ?? store.okxTickers[hit.symbol]?.last ?? hit.lastPrice,
                                        onOpenCurrent: { store.selectV7ScanHit(hit) },
                                        onOpenNewTab: {
                                            store.openTab(symbol: hit.symbol, period: hit.period)
                                        }
                                    )
                                }
                            }
                        }
                    }
                    .onChange(of: store.v7SelectedHitId) { _, nextId in
                        if let nextId {
                            withAnimation(.easeOut(duration: 0.14)) {
                                proxy.scrollTo(nextId, anchor: .center)
                            }
                        }
                    }
                }
            }

            readOnlyDisclaimerStrip
        }
    }

    // MARK: - Segmented Mode Switch & Direction / Lifecycle Filter

    private var modeSegmentedHeader: some View {
        HStack(spacing: 3) {
            ForEach(PlaybookV7ScanMode.allCases) { mode in
                let active = (store.v7ScanMode == mode)
                let cnt = (mode == .swing1H) ? swingCount : sniperCount
                let hasScanned = store.v7LastScannedAt[mode] != nil || (store.v7HitsByMode[mode]?.isEmpty == false)
                Button {
                    withAnimation(AppMotion.snappy) {
                        store.v7ScanMode = mode
                    }
                } label: {
                    HStack(spacing: 4) {
                        Text(mode.shortLabel)
                            .font(.system(size: 11, weight: active ? .semibold : .medium))
                            .foregroundStyle(active ? (palette.darkChrome ? Color(hex: 0x38BDF8) : palette.accent) : palette.textSecondary)
                            .lineLimit(1)
                        if hasScanned {
                            Text("(\(cnt))")
                                .font(.system(size: 10, weight: .semibold, design: .monospaced))
                                .monospacedDigit()
                                .foregroundStyle(active ? palette.textPrimary : palette.textMuted)
                        }
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 5)
                    .background {
                        if active {
                            RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous)
                                .fill(palette.controlActiveBg)
                                .overlay(
                                    RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous)
                                        .stroke(palette.hairline, lineWidth: 0.8)
                                )
                                .matchedGeometryEffect(id: "v7ScanModePill", in: modeNS)
                        }
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .help(mode.subtitle)
            }
        }
        .padding(2.5)
        .background(palette.controlTrackBg)
        .clipShape(RoundedRectangle(cornerRadius: AppRadius.card, style: .continuous))
        .padding(.horizontal, 10)
        .padding(.bottom, 7)
    }

    private var directionAndLifecycleStrip: some View {
        HStack(spacing: 4) {
                ForEach(PlaybookV7DirectionFilter.allCases) { dir in
                    let active = (store.v7DirectionFilter == dir)
                    let tint: Color = {
                        switch dir {
                        case .all: return palette.textPrimary
                        case .long: return palette.bull
                        case .short: return palette.bear
                        }
                    }()
                    Button {
                        withAnimation(AppMotion.snappy) {
                            store.v7DirectionFilter = dir
                        }
                    } label: {
                        Text(dir.rawValue)
                            .font(.system(size: 10.5, weight: active ? .semibold : .medium))
                            .foregroundStyle(active ? (dir == .all ? palette.textPrimary : tint) : palette.textSecondary)
                            .padding(.horizontal, 6.5)
                            .padding(.vertical, 3)
                            .background(
                                active
                                    ? (dir == .all ? palette.controlActiveBg : tint.opacity(palette.darkChrome ? 0.16 : 0.11))
                                    : Color.clear,
                                in: RoundedRectangle(cornerRadius: 4.5, style: .continuous)
                            )
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }

                Spacer(minLength: 2)

                let finishedCnt = store.v7HiddenFinishedCount
                if finishedCnt > 0 || store.v7ShowFinishedHits {
                    Button {
                        withAnimation(AppMotion.snappy) {
                            store.v7ShowFinishedHits.toggle()
                        }
                    } label: {
                        Text(store.v7ShowFinishedHits ? "含已结束 ✓" : "已结束(\(finishedCnt))")
                            .font(.system(size: 9.5, weight: .medium, design: .monospaced))
                            .monospacedDigit()
                            .foregroundStyle(store.v7ShowFinishedHits ? Color(hex: 0x38BDF8) : palette.textSecondary)
                            .padding(.horizontal, 5.5)
                            .padding(.vertical, 2.5)
                            .background(
                                store.v7ShowFinishedHits
                                    ? Color(hex: 0x22D3EE, opacity: 0.14)
                                    : palette.rowHoverBg,
                                in: RoundedRectangle(cornerRadius: 4, style: .continuous)
                            )
                            .overlay(
                                RoundedRectangle(cornerRadius: 4, style: .continuous)
                                    .stroke(store.v7ShowFinishedHits ? Color(hex: 0x22D3EE, opacity: 0.4) : palette.hairline, lineWidth: 0.6)
                            )
                    }
                    .buttonStyle(.plain)
                    .help("默认包含活跃与已结束机会；点击可隐藏或展开 7 天内已止损/已达目标的历史信号（重启不丢）")
                } else {
                    Text(statusCounterText)
                        .font(.system(size: 10, weight: .medium, design: .monospaced))
                        .monospacedDigit()
                        .foregroundStyle(isScanningCurrent ? Color(hex: 0x38BDF8) : palette.textSecondary)
                        .lineLimit(1)
                }
        }
        .padding(.horizontal, 10)
        .padding(.bottom, 7)
    }

    private func crowdingBanner(_ text: String) -> some View {
        HStack(spacing: 5) {
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.system(size: 10))
                .foregroundStyle(Color(hex: 0xF59E0B))
            Text(text)
                .font(.system(size: 10, weight: .medium))
                .foregroundStyle(Color(hex: 0xFDE68A))
                .lineLimit(2)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 5.5)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(hex: 0xF59E0B, opacity: palette.darkChrome ? 0.12 : 0.09))
        .overlay(alignment: .top) { Rectangle().fill(Color(hex: 0xF59E0B, opacity: 0.25)).frame(height: 0.5) }
    }

    private var statusCounterText: String {
        if isScanningCurrent {
            return "扫描 \(store.v7ScanCompleted)/\(max(1, store.v7ScanTotal))"
        }
        let universeN = store.v7LastUniverseCount[store.v7ScanMode] ?? store.v7ScanLimit.rawValue
        if store.v7LastScannedAt[store.v7ScanMode] == nil {
            return "待扫描 \(universeN) 币"
        }
        return "已扫 \(universeN) 币 · \(hits.count) 活跃"
    }

    private var scanProgressBar: some View {
        let ratio = min(1.0, max(0.04, Double(store.v7ScanCompleted) / Double(max(1, store.v7ScanTotal))))
        return GeometryReader { geo in
            ZStack(alignment: .leading) {
                Rectangle().fill(palette.hairline.opacity(0.45))
                Rectangle()
                    .fill(Color(hex: 0x22D3EE))
                    .frame(width: geo.size.width * ratio)
                    .animation(.easeOut(duration: 0.16), value: ratio)
            }
        }
        .frame(height: 1.5)
    }

    private var emptyOrScanningView: some View {
        let finishedCnt = store.v7HiddenFinishedCount
        return VStack(spacing: 9) {
            if isScanningCurrent {
                ProgressView()
                    .controlSize(.small)
                Text("正在并发扫描 Top \(max(1, store.v7ScanTotal)) 主流永续…")
                    .font(.system(size: 11.5, weight: .semibold))
                    .foregroundStyle(palette.textPrimary)
                Text(store.v7ScanMode.subtitle)
                    .font(.system(size: 10.5))
                    .foregroundStyle(palette.textMuted)
                    .multilineTextAlignment(.center)
            } else {
                Image(systemName: "waveform.path.ecg")
                    .font(.system(size: 20, weight: .light))
                    .foregroundStyle(palette.textMuted)
                Text(store.v7LastScannedAt[store.v7ScanMode] == nil ? "点击右上角刷新开始全市场扫描" : "当前暂无活跃可入场机会")
                    .font(.system(size: 11.5, weight: .semibold))
                    .foregroundStyle(palette.textPrimary)
                Text(finishedCnt > 0 && !store.v7ShowFinishedHits
                     ? "已自动过滤 \(finishedCnt) 笔 7 天内已止损或已达目标的历史单，避免误追死单。"
                     : (store.v7ScanMode == .swing1H
                        ? "回看近 72h 且保留 7 天历史，只展示尚未打损的 TL4H-L3 与 ±1.618 反转"
                        : "回看近 24h 且保留 7 天历史，只展示尚未打损或待破 MSB 的 1H大锚位顺势 5m 狙击"))
                    .font(.system(size: 10.5))
                    .foregroundStyle(palette.textSecondary)
                    .multilineTextAlignment(.center)

                HStack(spacing: 8) {
                    if finishedCnt > 0 && !store.v7ShowFinishedHits {
                        Button {
                            withAnimation(AppMotion.snappy) {
                                store.v7ShowFinishedHits = true
                            }
                        } label: {
                            Text("查看 \(finishedCnt) 笔已结束复盘")
                                .font(.system(size: 10.5, weight: .medium))
                                .foregroundStyle(palette.textPrimary)
                                .padding(.horizontal, 10)
                                .padding(.vertical, 5)
                                .background(palette.rowHoverBg)
                                .overlay(RoundedRectangle(cornerRadius: 6).stroke(palette.hairline, lineWidth: 0.8))
                                .clipShape(RoundedRectangle(cornerRadius: 6))
                        }
                        .buttonStyle(.plain)
                    }

                    Button {
                        store.refreshV7MarketScan(mode: store.v7ScanMode, force: true)
                    } label: {
                        HStack(spacing: 4) {
                            Image(systemName: "arrow.clockwise")
                                .font(.system(size: 10.5, weight: .semibold))
                            Text("重新扫描")
                                .font(.system(size: 10.5, weight: .semibold))
                        }
                        .foregroundStyle(palette.solidActiveFg)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                        .background(palette.solidActiveBg)
                        .clipShape(RoundedRectangle(cornerRadius: 6, style: .continuous))
                    }
                    .buttonStyle(.plain)
                }
                .padding(.top, 2)
            }
        }
        .padding(.horizontal, 18)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private var readOnlyDisclaimerStrip: some View {
        let universeN = store.v7LastUniverseCount[store.v7ScanMode] ?? store.v7ScanLimit.rawValue
        let unavailableN = store.v7UnavailableCount[store.v7ScanMode] ?? 0
        return HStack(spacing: 6) {
            Text(isScanningCurrent
                 ? "扫描中 \(store.v7ScanCompleted)/\(max(1, store.v7ScanTotal))…"
                 : universeN == 0 ? "暂无可扫描币种 · 等待分类与行情"
                 : (unavailableN > 0
                    ? "已扫 \(universeN) 币 · \(unavailableN) 币数据缺失"
                    : (store.v7ScanMode == .sniper5m
                       ? "已扫 \(universeN) 币 · 5m 收盘自动扫 · 留存7天"
                       : "已扫 \(universeN) 币 · 7天历史留存 · 点击切图")))
                .font(.system(size: 10, weight: .regular))
                .foregroundStyle(palette.textSecondary)
                .lineLimit(1)
            Spacer(minLength: 4)
            if let at = store.v7LastScannedAt[store.v7ScanMode] {
                Text(String(PriceFormatter.shanghaiShort(epochSeconds: at.timeIntervalSince1970).suffix(5)))
                    .font(.system(size: 10, weight: .medium, design: .monospaced))
                    .monospacedDigit()
                    .foregroundStyle(palette.textSecondary)
            }
        }
        .padding(.horizontal, 11)
        .frame(height: 24)
        .overlay(alignment: .top) { Rectangle().fill(palette.hairline.opacity(0.7)).frame(height: 0.5) }
    }
}

// MARK: - Single Scannable Radar Card Row

private struct PlaybookV7RadarRow: View {
    let hit: PlaybookV7ScanHit
    let palette: TerminalPalette
    let selected: Bool
    let livePrice: Double?
    let changePct: Double?
    let onSelect: () -> Void
    @State private var hovered = false

    private var badgeColor: Color {
        if hit.status == .stoppedOut || hit.status == .archived {
            return palette.textMuted
        }
        if hit.status == .watching {
            return Color(hex: 0xF59E0B)
        }
        switch hit.kind {
        case .tl4hBreak:
            return Color(hex: 0x22D3EE)
        case .stretchMR, .htfSniper, .m1a, .m1b, .m1c, .m1d:
            if hit.isLong {
                return palette.darkChrome ? Color(hex: 0x34D399) : palette.bull
            } else {
                return palette.darkChrome ? Color(hex: 0xFB7185) : palette.bear
            }
        default:
            if hit.isLong {
                return palette.darkChrome ? Color(hex: 0x34D399) : palette.bull
            } else {
                return palette.darkChrome ? Color(hex: 0xFB7185) : palette.bear
            }
        }
    }

    private var statusTint: Color {
        switch hit.status {
        case .freshEntry: return Color(hex: 0x22D3EE)
        case .watching: return Color(hex: 0xF59E0B)
        case .running: return palette.darkChrome ? Color(hex: 0x34D399) : palette.bull
        case .hitTarget: return palette.darkChrome ? Color(hex: 0x6EE7B7) : palette.bull
        case .stoppedOut: return palette.darkChrome ? Color(hex: 0xFB7185) : palette.bear
        case .archived: return palette.textMuted
        }
    }

    private var discoveryLabel: String {
        switch hit.discovery {
        case .live: return "实时"
        case .backfill: return "补扫"
        case nil: return hit.firstSeenAt == nil ? "旧记录" : "观察"
        }
    }

    private var discoveryTint: Color {
        switch hit.discovery {
        case .live: return Color(hex: 0x22D3EE)
        case .backfill: return Color(hex: 0xF59E0B)
        case nil: return palette.textMuted
        }
    }

    private var discoveryTimeText: String {
        guard let firstSeenAt = hit.firstSeenAt, firstSeenAt.isFinite, firstSeenAt > 0 else {
            return "首次发现 未记录"
        }
        let seconds = String(format: "%02d", Int(firstSeenAt.truncatingRemainder(dividingBy: 60)))
        return "首次发现 \(PriceFormatter.shanghaiShort(epochSeconds: firstSeenAt)):\(seconds)"
    }

    private var triggerCloseTimeText: String {
        guard hit.status != .watching else { return "尚未触发" }
        guard let triggerCloseTime = hit.triggerCloseTime,
              triggerCloseTime.isFinite,
              triggerCloseTime > 0 else {
            return "触发收盘 未记录"
        }
        return "触发收盘 \(PriceFormatter.shanghaiShort(epochSeconds: triggerCloseTime))"
    }

    var body: some View {
        Button(action: onSelect) {
            VStack(alignment: .leading, spacing: 5) {
                // Line 1: Symbol + Live Price + 24h %
                HStack(spacing: 6) {
                    CoinAvatarView(symbol: hit.symbol, size: 18)
                    Text(PriceFormatter.shortSymbol(hit.symbol))
                        .font(.system(size: 12.5, weight: .semibold))
                        .foregroundStyle(palette.textPrimary)
                        .lineLimit(1)
                    Spacer(minLength: 4)
                    Text(livePrice.map { PriceFormatter.format($0) } ?? "—")
                        .font(.system(size: 12, weight: .medium, design: .monospaced))
                        .monospacedDigit()
                        .foregroundStyle(palette.textPrimary)
                        .lineLimit(1)
                    Text(changePct.map { String(format: "%+.2f%%", $0) } ?? "—")
                        .font(.system(size: 10.5, weight: .medium, design: .monospaced))
                        .monospacedDigit()
                        .foregroundStyle((changePct ?? 0) >= 0 ? palette.bull : palette.bear)
                        .frame(width: 50, alignment: .trailing)
                        .lineLimit(1)
                }

                // Line 2: Semantic Opportunity Pill + Live Status + Discovery Source
                HStack(spacing: 5) {
                    Text(hit.badgeText)
                        .font(.system(size: 10.5, weight: .semibold))
                        .foregroundStyle(badgeColor)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(badgeColor.opacity(palette.darkChrome ? 0.14 : 0.10))
                        .overlay(
                            RoundedRectangle(cornerRadius: 3.5, style: .continuous)
                                .stroke(badgeColor.opacity(0.38), lineWidth: 0.75)
                        )
                        .clipShape(RoundedRectangle(cornerRadius: 3.5, style: .continuous))
                        .lineLimit(1)

                    Spacer(minLength: 4)

                    Text(hit.statusLabel)
                        .font(.system(size: 10, weight: .semibold, design: .monospaced))
                        .monospacedDigit()
                        .foregroundStyle(statusTint)
                        .padding(.horizontal, 5)
                        .padding(.vertical, 1.5)
                        .background(statusTint.opacity(palette.darkChrome ? 0.14 : 0.10), in: RoundedRectangle(cornerRadius: 3))
                        .lineLimit(1)

                    Text(discoveryLabel)
                        .font(.system(size: 9.5, weight: .semibold, design: .monospaced))
                        .monospacedDigit()
                        .foregroundStyle(discoveryTint)
                        .padding(.horizontal, 4.5)
                        .padding(.vertical, 1.5)
                        .background(discoveryTint.opacity(palette.darkChrome ? 0.14 : 0.10), in: RoundedRectangle(cornerRadius: 3))
                        .lineLimit(1)
                        .fixedSize()
                        .help("实时表示 5m 收盘自动扫描首次发现本根信号。手动、启动或后续扫描补回的信号标记为补扫。旧记录缺少首次发现时间。")
                }

                // Line 3: Confirmation close and first observation in Shanghai time.
                HStack(spacing: 7) {
                    Text(triggerCloseTimeText)
                    Spacer(minLength: 0)
                    Text(discoveryTimeText)
                }
                .font(.system(size: 9.5, weight: .regular, design: .monospaced))
                .monospacedDigit()
                .foregroundStyle(palette.textSecondary)
                .lineLimit(1)
                .minimumScaleFactor(0.85)
                .help("北京时间 · \(triggerCloseTimeText) · \(discoveryTimeText)")

                // Line 4: Compact Risk/Reward Ruler Summary
                if !hit.summaryNote.isEmpty {
                    Text(hit.summaryNote)
                        .font(.system(size: 10.5, weight: .regular, design: .monospaced))
                        .monospacedDigit()
                        .foregroundStyle(palette.textSecondary)
                        .lineLimit(1)
                        .truncationMode(.tail)
                }
            }
            .padding(.horizontal, 11)
            .padding(.vertical, 8.5)
            .frame(maxWidth: .infinity, alignment: .leading)
            .opacity(hit.isFinished ? 0.68 : 1.0)
            .background(selected ? palette.rowSelectedBg : (hovered ? palette.rowHoverBg : Color.clear))
            .overlay(alignment: .leading) {
                if selected {
                    Rectangle()
                        .fill(Color(hex: 0x22D3EE))
                        .frame(width: 2)
                }
            }
            .overlay(alignment: .bottom) {
                Rectangle()
                    .fill(palette.hairline)
                    .frame(height: 0.5)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .onHover { hovered = $0 }
    }
}

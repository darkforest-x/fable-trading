import SwiftUI

/// TradingView-style dual-mode centered modal for creating:
/// 1) K-line target price alerts (`/api/price-alerts`)
/// 2) Multi-timeframe condition signal alerts such as 1.618 Check/Cross ✓/× (`/api/alert-rules/custom`)
/// Design provenance: `docs/design/stitch-20261125-alarm-center/` (GEMINI_3_8_FLASH)
struct PriceAlertOverlay: View {
    var store: WorkspaceStore
    let draft: PriceAlertDraft
    let palette: TerminalPalette

    @State private var mode: AlertCreatorMode = .price

    // Price mode state
    @State private var priceText: String = ""
    @State private var direction: String = "above"

    // Condition mode state
    @State private var targetScope: String = "symbol" // "symbol" | "watchlist" | "all"
    @State private var condKind: String = "fanshen"   // "fanshen" | "order_v3" | "tl4h_break" | "tl4h_touch" | "cloud_12h"
    @State private var selectedTimeframes: Set<String> = ["1H", "4H"]
    @State private var selectedOrderV3Signals: Set<String> = ["agg_perfect", "spa", "real"]
    @State private var boundary: String = "week_1618"
    @State private var condDirection: String = "both"
    @State private var minTurnoverMusd: Double = 5.0

    // Shared state
    @State private var note: String = ""
    @State private var submitting = false
    @State private var errorMsg: String?
    @FocusState private var priceFocused: Bool

    private static let fanshenPeriods = ["15m", "30m", "1H", "4H", "12H", "1D"]
    private static let playbookV3Periods = ["15m", "30m", "1H", "2H", "4H"]
    private static let orderV3Periods = ["5m", "15m"]
    private static let touchPeriods = ["5m", "15m", "1H"]
    private static let turnoverOptions: [(Double, String)] = [
        (0.0, "不限成交额"),
        (2.0, "24h ≥ 200万U"),
        (5.0, "24h ≥ 500万U"),
        (20.0, "24h ≥ 2000万U"),
    ]

    var body: some View {
        ZStack {
            Color.black.opacity(palette.darkChrome ? 0.52 : 0.28)
                .ignoresSafeArea()
                .onTapGesture { close() }

            VStack(alignment: .leading, spacing: 13) {
                headerRow
                modeSegmentedControl

                if mode == .price {
                    priceFormContent
                } else {
                    conditionFormContent
                }

                noteField

                if let errorMsg {
                    Text(errorMsg)
                        .font(.system(size: 11))
                        .foregroundStyle(palette.bear)
                }

                footerRow
            }
            .padding(16)
            .frame(width: 426)
            .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: 10, isModal: true)
            .shadow(color: Color.black.opacity(0.45), radius: 24, y: 10)
        }
        .onAppear {
            mode = draft.initialMode
            priceText = draft.targetPrice.map {
                PriceFormatter.format($0).replacingOccurrences(of: ",", with: "")
            } ?? ""
            note = draft.note
            if let target = draft.targetPrice, let ref = draft.referencePrice, ref > 0 {
                direction = target >= ref ? "above" : "below"
            }
            let curTf = store.activeTab.effectivePeriod.rawValue
            if Self.fanshenPeriods.contains(curTf) {
                selectedTimeframes = Set(["1H", "4H", curTf])
            }
            if mode == .price {
                priceFocused = true
            }
        }
        .onExitCommand { close() }
    }

    // MARK: - Header & Mode Switch

    private var headerRow: some View {
        HStack(spacing: 8) {
            CoinAvatarView(symbol: draft.symbol, size: 20)
            VStack(alignment: .leading, spacing: 1) {
                Text("添加报警 · \(PriceFormatter.tabSymbol(draft.symbol))")
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundStyle(palette.textPrimary)
                let modeHint: String = {
                    if !store.usesLocalPriceAlerts {
                        return mode == .price ? "实时行情监控 · 触发推送 TG / Bark" : "24h 后台收盘确认检测 · 触发推送 TG / Bark"
                    }
                    let ch = store.notificationProfile.hasAnyCustomChannel
                        ? "推个人 Bark / TG 与系统通知"
                        : "推系统通知（右下铃铛可配个人 Bark / TG）"
                    return mode == .price ? "本机独立实时监控 · \(ch)" : "本机独立收盘检测 · \(ch)"
                }()
                if let ref = draft.referencePrice, mode == .price {
                    Text("当前参考价 \(PriceFormatter.format(ref)) · \(modeHint)")
                        .font(.system(size: 10.5))
                        .foregroundStyle(palette.textMuted)
                } else {
                    Text(modeHint)
                        .font(.system(size: 10.5))
                        .foregroundStyle(palette.textMuted)
                }
            }
            Spacer()
            Button { close() } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 11, weight: .semibold))
                    .foregroundStyle(palette.textSecondary)
                    .frame(width: 24, height: 24)
                    .background(palette.rowHoverBg)
                    .clipShape(Circle())
            }
            .buttonStyle(.plain)
        }
    }

    private var modeSegmentedControl: some View {
        HStack(spacing: 3) {
            ForEach(AlertCreatorMode.allCases, id: \.rawValue) { item in
                let active = (mode == item)
                Button {
                    withAnimation(.easeOut(duration: 0.14)) {
                        mode = item
                        errorMsg = nil
                        if item == .price { priceFocused = true }
                    }
                } label: {
                    Text(item.rawValue)
                        .font(.system(size: 11.5, weight: active ? .semibold : .medium))
                        .foregroundStyle(active ? palette.solidActiveFg : palette.textSecondary)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 6)
                        .background(active ? palette.solidActiveBg : Color.clear)
                        .clipShape(RoundedRectangle(cornerRadius: 5))
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
        }
        .padding(3)
        .background(palette.titlebarBg)
        .overlay(RoundedRectangle(cornerRadius: 6).stroke(palette.hairline, lineWidth: 1))
        .clipShape(RoundedRectangle(cornerRadius: 6))
    }

    // MARK: - Mode 1: Price Alert Form

    private var priceFormContent: some View {
        HStack(alignment: .top, spacing: 8) {
            VStack(alignment: .leading, spacing: 4) {
                Text("触发条件")
                    .font(.system(size: 10.5))
                    .foregroundStyle(palette.textSecondary)
                HStack(spacing: 4) {
                    dirButton("above", title: "涨破 ≥", color: palette.bull)
                    dirButton("below", title: "跌破 ≤", color: palette.bear)
                }
            }

            VStack(alignment: .leading, spacing: 4) {
                Text("目标价格 (USDT)")
                    .font(.system(size: 10.5))
                    .foregroundStyle(palette.textSecondary)
                TextField("输入价格", text: $priceText)
                    .textFieldStyle(.plain)
                    .font(.system(size: 13, weight: .semibold, design: .monospaced))
                    .foregroundStyle(palette.textPrimary)
                    .padding(.horizontal, 9)
                    .padding(.vertical, 6)
                    .background(palette.titlebarBg)
                    .overlay(RoundedRectangle(cornerRadius: 5).stroke(palette.hairline, lineWidth: 1))
                    .clipShape(RoundedRectangle(cornerRadius: 5))
                    .focused($priceFocused)
                    .onSubmit { submit() }
                    .onChange(of: priceText) { _, val in
                        if let p = Self.parsePriceInput(val), let ref = draft.referencePrice, ref > 0 {
                            direction = p >= ref ? "above" : "below"
                        }
                    }
                if draft.referencePrice == nil {
                    Text(draft.targetPrice == nil ? "暂无报价，请手动输入目标价" : "暂无报价，请核对目标价和方向")
                        .font(.system(size: 10.5))
                        .foregroundStyle(palette.warn)
                }
            }
        }
    }

    // MARK: - Mode 2: Condition Signal Form

    private var conditionFormContent: some View {
        VStack(alignment: .leading, spacing: 11) {
            // 1. Condition kind selector
            VStack(alignment: .leading, spacing: 5) {
                Text("触发条件类型")
                    .font(.system(size: 10.5, weight: .medium))
                    .foregroundStyle(palette.textSecondary)
                HStack(spacing: 5) {
                    choicePill(selected: condKind == "fanshen", title: "1.618 勾叉 (✓/×)") {
                        condKind = "fanshen"
                        if selectedTimeframes.intersection(Self.fanshenPeriods).isEmpty {
                            selectedTimeframes = ["1H", "4H"]
                        }
                    }
                    choicePill(selected: condKind == "order_v3", title: "做单指标 V3.0") {
                        condKind = "order_v3"
                        if targetScope == "all" { targetScope = "watchlist" }
                        let valid = selectedTimeframes.intersection(Self.orderV3Periods)
                        selectedTimeframes = valid.isEmpty ? Set(Self.orderV3Periods) : valid
                    }
                    choicePill(selected: condKind == "cloud_12h", title: "12H 云带收回") {
                        condKind = "cloud_12h"
                    }
                }
                HStack(spacing: 5) {
                    choicePill(selected: condKind == "playbook_v3", title: "模型标注 V3.0") {
                        condKind = "playbook_v3"
                        let valid = selectedTimeframes.intersection(Self.playbookV3Periods)
                        selectedTimeframes = valid.isEmpty ? ["1H"] : valid
                    }
                    choicePill(selected: condKind == "tl4h_break", title: "4H 趋势线上破") {
                        condKind = "tl4h_break"
                    }
                    choicePill(selected: condKind == "tl4h_touch", title: "4H 趋势线触达") {
                        condKind = "tl4h_touch"
                        selectedTimeframes = Set(selectedTimeframes.filter { Self.touchPeriods.contains($0) })
                        if selectedTimeframes.isEmpty { selectedTimeframes = ["1H"] }
                    }
                }
            }

            // 2. Scope selector
            VStack(alignment: .leading, spacing: 5) {
                HStack {
                    Text("监控范围")
                        .font(.system(size: 10.5, weight: .medium))
                        .foregroundStyle(palette.textSecondary)
                    Spacer()
                    if targetScope == "all" && condKind != "order_v3" && !store.usesLocalPriceAlerts {
                        Menu {
                            ForEach(Self.turnoverOptions, id: \.0) { val, label in
                                Button(label) { minTurnoverMusd = val }
                            }
                        } label: {
                            HStack(spacing: 3) {
                                Text(minTurnoverMusd > 0 ? "过滤: 24h ≥ \(Int(minTurnoverMusd))M" : "过滤: 不限成交额")
                                    .font(.system(size: 10, weight: .medium))
                                Image(systemName: "chevron.down")
                                    .font(.system(size: 8.5, weight: .semibold))
                            }
                            .foregroundStyle(palette.accent)
                        }
                        .menuStyle(.borderlessButton)
                        .menuIndicator(.hidden)
                        .fixedSize()
                    } else if store.usesLocalPriceAlerts || condKind == "order_v3" {
                        Text(store.usesLocalPriceAlerts ? "本机独立运行 · 单币或自选 Top50" : "单币或自选 Top50")
                            .font(.system(size: 10))
                            .foregroundStyle(palette.textMuted)
                    }
                }

                HStack(spacing: 5) {
                    choicePill(selected: targetScope == "symbol", title: "当前合约 (\(PriceFormatter.shortSymbol(draft.symbol)))") {
                        targetScope = "symbol"
                    }
                    choicePill(selected: targetScope == "watchlist", title: "Watchlist 自选") {
                        targetScope = "watchlist"
                    }
                    if condKind != "order_v3" && !store.usesLocalPriceAlerts {
                        choicePill(selected: targetScope == "all", title: minTurnoverMusd > 0 ? "全市场 (≥\(Int(minTurnoverMusd))M)" : "全市场") {
                            targetScope = "all"
                        }
                    }
                }
            }

            // 3. Timeframes selector
            VStack(alignment: .leading, spacing: 5) {
                HStack {
                    Text(condKind == "tl4h_touch" ? "触达周期（多选）" : "确认周期（多选）")
                        .font(.system(size: 10.5, weight: .medium))
                        .foregroundStyle(palette.textSecondary)
                    Spacer()
                    Text(condKind == "tl4h_touch" ? "盘中首次高点触线" : "K 线收盘有效确认")
                        .font(.system(size: 10, weight: .medium))
                        .foregroundStyle(palette.accent)
                }

                if condKind == "fanshen" {
                    HStack(spacing: 5) {
                        ForEach(Self.fanshenPeriods, id: \.self) { tf in
                            timeframePill(tf, allowed: Self.fanshenPeriods)
                        }
                    }
                } else if condKind == "playbook_v3" {
                    HStack(spacing: 5) {
                        ForEach(Self.playbookV3Periods, id: \.self) { tf in
                            timeframePill(tf, allowed: Self.playbookV3Periods)
                        }
                        Spacer()
                    }
                } else if condKind == "order_v3" {
                    HStack(spacing: 5) {
                        ForEach(Self.orderV3Periods, id: \.self) { tf in
                            timeframePill(tf, allowed: Self.orderV3Periods)
                        }
                        Spacer()
                    }
                } else if condKind == "tl4h_touch" {
                    HStack(spacing: 5) {
                        ForEach(Self.touchPeriods, id: \.self) { tf in
                            timeframePill(tf, allowed: Self.touchPeriods)
                        }
                        Spacer()
                    }
                } else {
                    Text(condKind == "tl4h_break"
                         ? "固定周期：1H 收盘有效上破 4H 下降主趋势线"
                         : "固定周期：UTC 12H 收盘顺 EMA20/50 云带刺破周 1.618 收回")
                        .font(.system(size: 11))
                        .foregroundStyle(palette.textMuted)
                        .padding(.horizontal, 9)
                        .padding(.vertical, 6)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(palette.titlebarBg)
                        .clipShape(RoundedRectangle(cornerRadius: 5))
                }
            }

            // 3.5 Order V3 signal tiers selector (multi-select)
            if condKind == "order_v3" {
                VStack(alignment: .leading, spacing: 5) {
                    HStack {
                        Text("做单指标分级（精选多选）")
                            .font(.system(size: 10.5, weight: .medium))
                            .foregroundStyle(palette.textSecondary)
                        Spacer()
                        Text("聚(全) 包含 RR≥3，同选不重复推送")
                            .font(.system(size: 9.5))
                            .foregroundStyle(palette.textMuted)
                    }
                    HStack(spacing: 5) {
                        ForEach(OrderV3SignalTier.allKeys, id: \.self) { sig in
                            orderV3SignalPill(sig)
                        }
                    }
                }
            }

            // 4. Boundary & Direction (when applicable)
            if condKind == "fanshen" || condKind == "cloud_12h" || condKind == "order_v3" {
                HStack(spacing: 8) {
                    if condKind == "fanshen" {
                        VStack(alignment: .leading, spacing: 4) {
                            Text("边界过滤")
                                .font(.system(size: 10.5, weight: .medium))
                                .foregroundStyle(palette.textSecondary)
                            Menu {
                                Button("周 1.618 外（默认）") { boundary = "week_1618" }
                                Button("周一高低点外") { boundary = "monday_hl" }
                            } label: {
                                HStack {
                                    Text(boundaryLabel(boundary))
                                        .font(.system(size: 11.5, weight: .medium))
                                        .foregroundStyle(palette.textPrimary)
                                    Spacer()
                                    Image(systemName: "chevron.down")
                                        .font(.system(size: 9.5, weight: .semibold))
                                        .foregroundStyle(palette.textSecondary)
                                }
                                .padding(.horizontal, 9)
                                .padding(.vertical, 6)
                                .frame(maxWidth: .infinity)
                                .background(palette.titlebarBg)
                                .overlay(RoundedRectangle(cornerRadius: 5).stroke(palette.hairline, lineWidth: 1))
                                .clipShape(RoundedRectangle(cornerRadius: 5))
                            }
                            .menuStyle(.borderlessButton)
                            .menuIndicator(.hidden)
                        }
                    }

                    VStack(alignment: .leading, spacing: 4) {
                        Text("信号方向")
                            .font(.system(size: 10.5, weight: .medium))
                            .foregroundStyle(palette.textSecondary)
                        HStack(spacing: 4) {
                            choicePill(selected: condDirection == "both", title: "双向") { condDirection = "both" }
                            choicePill(selected: condDirection == "long", title: "多 ✓", activeColor: palette.bull) { condDirection = "long" }
                            choicePill(selected: condDirection == "short", title: "空 ×", activeColor: palette.bear) { condDirection = "short" }
                        }
                    }
                }
            }
        }
    }

    private var noteField: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text("备注（可选，会随通知发送）")
                .font(.system(size: 10.5))
                .foregroundStyle(palette.textSecondary)
            TextField(
                mode == .price
                    ? "例如：4H 压力线回踩确认 / 破位止损提醒…"
                    : (condKind == "order_v3" ? "例如：重点盯 5m/15m 聚多 RR≥3 共振机会…" : "例如：重点盯 1H 顶背离红叉做空机会…"),
                text: $note
            )
            .textFieldStyle(.plain)
            .font(.system(size: 12))
            .foregroundStyle(palette.textPrimary)
            .padding(.horizontal, 9)
            .padding(.vertical, 6)
            .background(palette.titlebarBg)
            .overlay(RoundedRectangle(cornerRadius: 5).stroke(palette.hairline, lineWidth: 1))
            .clipShape(RoundedRectangle(cornerRadius: 5))
            .onSubmit { submit() }
        }
    }

    private var footerRow: some View {
        let invalidPrice = mode == .price && Self.parsePriceInput(priceText) == nil
        return HStack {
            if mode == .price, let p = Self.parsePriceInput(priceText), let ref = draft.referencePrice, ref > 0 {
                let diffPct = (p / ref - 1) * 100
                Text(String(format: "距现价 %+.2f%%", diffPct))
                    .font(.system(size: 11, design: .monospaced))
                    .foregroundStyle(diffPct >= 0 ? palette.bull : palette.bear)
            } else if mode == .condition {
                HStack(spacing: 5) {
                    Circle()
                        .fill(palette.bull)
                        .frame(width: 6, height: 6)
                    Text("只推开启后新确认信号，不补发历史")
                        .font(.system(size: 10.5))
                        .foregroundStyle(palette.textMuted)
                }
            }
            Spacer()
            Button("取消") { close() }
                .buttonStyle(.plain)
                .font(.system(size: 11.5))
                .foregroundStyle(palette.textSecondary)
                .padding(.horizontal, 12)
                .padding(.vertical, 6)
                .background(palette.rowHoverBg)
                .clipShape(RoundedRectangle(cornerRadius: 5))

            Button {
                submit()
            } label: {
                HStack(spacing: 4) {
                    if submitting { ProgressView().controlSize(.small) }
                    Text("创建报警")
                        .font(.system(size: 11.5, weight: .semibold))
                }
                .foregroundStyle(.white)
                .padding(.horizontal, 14)
                .padding(.vertical, 6)
                .background(mode == .price ? palette.warn : palette.accent)
                .clipShape(RoundedRectangle(cornerRadius: 5))
            }
            .buttonStyle(.plain)
            .disabled(submitting || invalidPrice)
            .opacity(invalidPrice ? 0.5 : 1)
        }
    }

    // MARK: - Small Reusable Controls

    private func choicePill(selected: Bool, title: String, activeColor: Color? = nil, action: @escaping () -> Void) -> some View {
        let fill = activeColor ?? palette.accent
        return Button(action: action) {
            Text(title)
                .font(.system(size: 10.5, weight: selected ? .semibold : .medium))
                .foregroundStyle(selected ? .white : palette.textSecondary)
                .lineLimit(1)
                .padding(.horizontal, 8)
                .padding(.vertical, 5.5)
                .frame(maxWidth: .infinity)
                .background(selected ? fill : palette.titlebarBg)
                .overlay(RoundedRectangle(cornerRadius: 5).stroke(selected ? Color.clear : palette.hairline, lineWidth: 1))
                .clipShape(RoundedRectangle(cornerRadius: 5))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    private func timeframePill(_ tf: String, allowed: [String]) -> some View {
        let selected = selectedTimeframes.contains(tf)
        return Button {
            if selected {
                if selectedTimeframes.intersection(allowed).count > 1 {
                    selectedTimeframes.remove(tf)
                }
            } else {
                selectedTimeframes.insert(tf)
            }
        } label: {
            Text(tf)
                .font(.system(size: 11, weight: selected ? .bold : .medium, design: .monospaced))
                .foregroundStyle(selected ? .white : palette.textSecondary)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 5.5)
                .background(selected ? palette.accent : palette.titlebarBg)
                .overlay(RoundedRectangle(cornerRadius: 5).stroke(selected ? Color.clear : palette.hairline, lineWidth: 1))
                .clipShape(RoundedRectangle(cornerRadius: 5))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    private func orderV3TierColor(_ key: String) -> Color {
        palette.orderV3TierColor(key)
    }

    private func orderV3SignalPill(_ sig: String) -> some View {
        let selected = selectedOrderV3Signals.contains(sig)
        let tint = orderV3TierColor(sig)
        return Button {
            if selected {
                if selectedOrderV3Signals.count > 1 {
                    selectedOrderV3Signals.remove(sig)
                }
            } else {
                selectedOrderV3Signals.insert(sig)
            }
        } label: {
            Text(OrderV3SignalTier.shortLabel(sig))
                .font(.system(size: 10, weight: selected ? .semibold : .medium))
                .foregroundStyle(selected ? tint : palette.textSecondary)
                .lineLimit(1)
                .frame(maxWidth: .infinity)
                .padding(.horizontal, 4)
                .padding(.vertical, 5.5)
                .background(selected ? tint.opacity(0.16) : palette.titlebarBg)
                .overlay(RoundedRectangle(cornerRadius: 5).stroke(selected ? tint.opacity(0.65) : palette.hairline, lineWidth: 1))
                .clipShape(RoundedRectangle(cornerRadius: 5))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    private func dirButton(_ key: String, title: String, color: Color) -> some View {
        let active = (direction == key)
        return Button {
            direction = key
        } label: {
            Text(title)
                .font(.system(size: 11, weight: active ? .semibold : .medium))
                .foregroundStyle(active ? .white : palette.textSecondary)
                .padding(.horizontal, 10)
                .padding(.vertical, 6)
                .background(active ? color : palette.titlebarBg)
                .overlay(RoundedRectangle(cornerRadius: 5).stroke(active ? Color.clear : palette.hairline, lineWidth: 1))
                .clipShape(RoundedRectangle(cornerRadius: 5))
        }
        .buttonStyle(.plain)
    }

    private func boundaryLabel(_ key: String) -> String {
        switch key {
        case "monday_hl": return "周一高低点外"
        default: return "周 1.618 外"
        }
    }

    static func parsePriceInput(_ raw: String) -> Double? {
        let cleaned = raw
            .replacingOccurrences(of: ",", with: "")
            .replacingOccurrences(of: "，", with: "")
            .replacingOccurrences(of: " ", with: "")
            .trimmingCharacters(in: .whitespacesAndNewlines)
        guard let price = Double(cleaned), price.isFinite, price > 0 else { return nil }
        return price
    }

    private func submit() {
        guard !submitting else { return }
        if mode == .price {
            guard let price = Self.parsePriceInput(priceText) else {
                errorMsg = "请输入大于 0 的有效价格"
                return
            }
            submitting = true
            errorMsg = nil
            Task {
                do {
                    try await store.createPriceAlert(
                        symbol: draft.symbol,
                        targetPrice: price,
                        direction: direction,
                        note: note.trimmingCharacters(in: .whitespacesAndNewlines)
                    )
                    await MainActor.run {
                        store.showToast("🔔 已添加价格报警 · \(PriceFormatter.shortSymbol(draft.symbol)) \(direction == "above" ? "≥" : "≤") \(PriceFormatter.format(price))")
                        close()
                    }
                } catch {
                    await MainActor.run {
                        submitting = false
                        errorMsg = error.localizedDescription
                    }
                }
            }
        } else {
            let orderedTfs: [String] = {
                switch condKind {
                case "tl4h_break": return ["1H"]
                case "cloud_12h": return ["12H"]
                case "playbook_v3": return Self.playbookV3Periods.filter { selectedTimeframes.contains($0) }
                case "order_v3": return Self.orderV3Periods.filter { selectedTimeframes.contains($0) }
                case "tl4h_touch": return Self.touchPeriods.filter { selectedTimeframes.contains($0) }
                default: return Self.fanshenPeriods.filter { selectedTimeframes.contains($0) }
                }
            }()
            guard !orderedTfs.isEmpty else {
                errorMsg = "请至少选择一个确认周期"
                return
            }
            let orderedSigs: [String]? = condKind == "order_v3"
                ? OrderV3SignalTier.allKeys.filter { selectedOrderV3Signals.contains($0) }
                : nil
            if condKind == "order_v3", (orderedSigs ?? []).isEmpty {
                errorMsg = "请至少选择一个做单指标 V3.0 信号档位"
                return
            }
            let effectiveScope = (condKind == "order_v3" && targetScope == "all") ? "watchlist" : targetScope
            submitting = true
            errorMsg = nil
            let cleanNote = note.trimmingCharacters(in: .whitespacesAndNewlines)
            Task {
                do {
                    try await store.createCustomConditionAlert(
                        kind: condKind,
                        targetScope: effectiveScope,
                        symbol: draft.symbol,
                        timeframes: orderedTfs,
                        signals: orderedSigs,
                        boundary: boundary,
                        direction: condDirection,
                        minTurnoverMusd: effectiveScope == "all" ? minTurnoverMusd : 0.0,
                        note: cleanNote
                    )
                    await MainActor.run {
                        let scopeName = effectiveScope == "symbol" ? PriceFormatter.shortSymbol(draft.symbol) : (effectiveScope == "watchlist" ? "自选列表" : "全市场")
                        store.showToast("🔔 已添加条件报警 · \(scopeName) (\(orderedTfs.joined(separator: "/")))")
                        close()
                    }
                } catch {
                    await MainActor.run {
                        submitting = false
                        errorMsg = error.localizedDescription
                    }
                }
            }
        }
    }

    private func close() {
        withAnimation(.easeOut(duration: 0.14)) {
            store.alertDraft = nil
        }
    }
}

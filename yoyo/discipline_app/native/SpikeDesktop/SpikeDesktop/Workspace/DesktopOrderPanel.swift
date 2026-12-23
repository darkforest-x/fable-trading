import SwiftUI

/// Native adaptation of Stitch order panel 76c88003395d4f7cb9b4ad2968470180 and paper switcher 2866a3b378084dd1943cad11699d14fa.
struct DesktopOrderPanel: View {
    typealias Order = DesktopOrder
    @Bindable var session: DesktopOrderSession
    let store: WorkspaceStore
    let palette: TerminalPalette
    @State private var showTargets = false
    @State private var showDetails = false
    @State private var lastLiveID: String?
    @State private var escapeMonitor: Any?
    @FocusState private var focus: Field?
    private enum Field { case price, stop, multiple, first, second }

    private var coin: String { PriceFormatter.shortSymbol(session.symbol) }
    private var long: Bool { session.draft.side == "long" }
    private var side: String { long ? "做多" : "做空" }
    private var tint: Color { long ? palette.bull : palette.bear }
    private var ink: Color { palette.darkChrome ? Color.black : Color.white }
    private var rule: some View { Rectangle().fill(palette.hairline).frame(height: 1) }
    private var paper: Bool { session.account?.isPaper == true }
    private var liveAccounts: [Order.Account] { session.accounts.filter { !$0.isPaper } }
    private var environmentLabel: String { paper ? "模拟" : (fixture ? "测试" : "实盘") }
    private var fixture: Bool {
        #if DEBUG
        return ProcessInfo.processInfo.environment["SPIKE_ORDER_FIXTURE"] == "1"
        #else
        return false
        #endif
    }

    var body: some View {
        VStack(spacing: 12) {
            header
            rule
            if let intent = session.intent {
                progress(intent)
            } else if let review = session.review {
                confirmation(review)
            } else if let market = session.market {
                let section = paper ? session.selectedSection : .entry
                if market.snapshot.coolingDown {
                    TimelineView(.periodic(from: .now, by: 1)) { context in
                        HStack(spacing: 7) {
                            Image(systemName: "lock.fill")
                            Text("冷静期 · 暂停开仓和加仓")
                            Spacer()
                            Text(market.cooldownText(at: context.date)).fontWeight(.semibold)
                        }
                        .font(.system(size: 12)).foregroundStyle(palette.warn)
                        .padding(.horizontal, 11).frame(height: 34)
                        .background(palette.warn.opacity(0.1), in: RoundedRectangle(cornerRadius: 8))
                        .help("连续 3 笔净亏损后停 24 小时，仍可管理持仓和撤单")
                    }
                }
                if paper {
                    PaperBookTabs(market: market, selection: section, palette: palette) { next in
                        focus = nil
                        session.issue = nil
                        session.selectedSection = next
                    }
                    .disabled(session.busy)
                }
                if section == .entry {
                    entryForm(market)
                } else if section == .history {
                    PaperHistoryList(session: session, store: store, palette: palette)
                } else {
                    PaperBookList(section: section, market: market, session: session, store: store, palette: palette)
                        .id(section)
                        .disabled(session.busy)
                    if let issue = session.issue { warning(issue) }
                }
            } else {
                Spacer()
                if let issue = session.connectionIssue {
                    Image(systemName: "exclamationmark.triangle").font(.title2).foregroundStyle(palette.warn)
                    warning(issue)
                    Button("重新连接") { session.refreshID = UUID() }
                } else {
                    ProgressView().controlSize(.small)
                    Text("核对本机交易账户…").foregroundStyle(palette.textSecondary)
                }
                Spacer()
            }
        }
        .padding(16)
        .frame(maxHeight: .infinity)
        .font(.system(size: 13))
        .monospacedDigit()
        .foregroundStyle(palette.textPrimary)
        .background(palette.sidebarBg, in: RoundedRectangle(cornerRadius: AppRadius.panel))
        .overlay(RoundedRectangle(cornerRadius: AppRadius.panel).strokeBorder(palette.hairline))
        .onAppear { [store, session] in
            // The chart's keyboard monitor is suspended while the ticket is open.
            guard escapeMonitor == nil else { return }
            escapeMonitor = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak store, weak session] event in
                guard event.keyCode == 53, let store, let session, store.orderSession === session,
                      !store.hasModalOverlayOpen, let window = event.window, window.isMainWindow,
                      window.attachedSheet == nil, !(window.firstResponder is NSText) else { return event }
                store.dismissOrderStep()
                return nil
            }
        }
        .onDisappear {
            if let escapeMonitor { NSEvent.removeMonitor(escapeMonitor) }
            escapeMonitor = nil
        }
        .onChange(of: session.receipt?.automaticReturnID, initial: true) { _, id in
            guard let id, let result = session.receipt, let intent = session.intent,
                  store.orderSession === session, session.returnAfterSuccess(id) else { return }
            focus = nil
            showTargets = false
            store.showToast("\(environmentLabel) · \(PriceFormatter.shortSymbol(intent.symbol)) \(result.title)")
        }
        .onChange(of: session.review?.id) { _, _ in showDetails = false }
        .onChange(of: session.account) { _, account in
            if let account {
                store.chartAccount = account
                store.orderAccountID = account.id
            }
            if let account, !account.isPaper { lastLiveID = account.id }
        }
        .onChange(of: session.chartLimitID) { _, id in
            if id != nil { focus = nil }
        }
        .onChange(of: session.draft.targets) { _, targets in
            if targets.contains(where: { !$0.isEmpty }) { showTargets = true }
        }
        .task(id: session.refreshID) { await session.follow() }
    }

    private var header: some View {
        VStack(spacing: 10) {
            HStack(spacing: 7) {
                CoinAvatarView(symbol: session.symbol, size: 22)
                Text("\(coin) / USDT 永续").font(.system(size: 15, weight: .semibold))
                    .lineLimit(1).minimumScaleFactor(0.75).layoutPriority(1)
                ViewThatFits(in: .horizontal) {
                    Text("OKX").font(.caption).foregroundStyle(palette.textSecondary).fixedSize()
                    Color.clear.frame(width: 0, height: 0)
                }
                Spacer(minLength: 0)
                if session.account != nil {
                    HStack(spacing: 2) {
                        environmentButton("模拟", selected: paper, color: palette.accent, account: .paper)
                        environmentButton(fixture ? "测试" : "实盘", selected: !paper, color: palette.warn,
                                          account: liveAccounts.first { $0.id == lastLiveID } ?? liveAccounts.first)
                    }
                    .padding(3).background(palette.gutterBg, in: RoundedRectangle(cornerRadius: 7))
                    .overlay(RoundedRectangle(cornerRadius: 7).strokeBorder(palette.hairline))
                    .disabled(session.intent != nil || session.busy)
                }
                Button { store.orderSession = nil } label: {
                    Image(systemName: "xmark").frame(width: 24, height: 24).contentShape(Rectangle())
                }
                .buttonStyle(.plain).help("关闭下单面板")
            }
            HStack(spacing: 8) {
                if let account = session.account, !paper {
                    if liveAccounts.count > 1 && session.intent == nil {
                        Menu {
                            ForEach(liveAccounts) { next in
                                Button { select(next) } label: {
                                    if next == account { Label(next.name, systemImage: "checkmark") }
                                    else { Text(next.name) }
                                }
                            }
                        } label: { Text(account.name).lineLimit(1) }
                        .frame(maxWidth: 110).disabled(session.busy)
                    } else {
                        Text(account.name).font(.caption).lineLimit(1).help(account.name)
                    }
                    Spacer(minLength: 0)
                }
                if let budget = session.review?.budget ?? session.market?.budget {
                    Text("余额 \(budget.cash.formatted(.number.precision(.fractionLength(0...2)))) U")
                        .lineLimit(1).minimumScaleFactor(0.75).layoutPriority(1)
                        .foregroundStyle(palette.textSecondary).font(.system(size: 12))
                        .help("USDT 现金余额，不含未实现盈亏")
                    Spacer(minLength: 0)
                    let multiple = budget.currentMultiple
                    let leverage = multiple.map { Order.format($0) + "×" } ?? "—"
                    HStack(spacing: 4) {
                        Text("总杠杆").foregroundStyle(palette.textSecondary)
                        Text(leverage).fontWeight(.semibold)
                            .foregroundStyle((multiple ?? 0) >= budget.totalCap ? palette.warn : palette.textPrimary)
                    }
                    .font(.system(size: 12)).lineLimit(1).minimumScaleFactor(0.8)
                    .accessibilityElement(children: .combine)
                    .help("全账户持仓与开仓挂单名义金额合计 ÷ USDT 现金余额，不含本次草稿")
                }
                if paper {
                    Spacer(minLength: 0)
                    if let raw = session.market?.snapshot.equity, let equity = Decimal(string: raw) {
                        Text("权益 \(equity.formatted(.number.precision(.fractionLength(2)))) U")
                            .font(.system(size: 12)).foregroundStyle(palette.textSecondary)
                            .lineLimit(1).minimumScaleFactor(0.75)
                            .help("模拟账户权益，包含持仓浮动盈亏")
                    }
                }
            }
        }
    }

    private func select(_ account: Order.Account) {
        guard account != session.account, !session.busy, session.intent == nil else { return }
        focus = nil
        showTargets = false
        session.select(account)
        if let active = session.account { store.chartAccount = active }
        store.orderAccountID = session.account?.id
    }

    private func environmentButton(_ name: String, selected: Bool, color: Color, account: Order.Account?) -> some View {
        Button {
            if let account { select(account) }
        } label: {
            Text(name).font(.system(size: 12, weight: selected ? .semibold : .medium))
                .foregroundStyle(selected ? color : palette.textSecondary)
                .frame(width: 40, height: 22)
                .background(selected ? color.opacity(0.15) : .clear, in: RoundedRectangle(cornerRadius: 5))
                .overlay(RoundedRectangle(cornerRadius: 5).strokeBorder(selected ? color.opacity(0.5) : .clear))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(selected ? .isSelected : [])
        .help(account == nil ? "本机实盘服务不可用，重新打开面板后再试" : "切换到\(name)账户")
        .disabled(account == nil)
    }

    /// Stitch 437571a5404d49cf8daad09c2172ceec. Keep preview inside the ticket,
    /// so it never covers a position action as the user scrolls.
    private func entryForm(_ market: Order.Market) -> some View {
        let capacity = Order.ScaleInCapacity(market, draft: session.draft)
        let problem = validation(market) ?? capacity?.blocked
        let direction = market.position == nil ? side : (long ? "加多" : "加空")
        return ScrollView {
            LazyVStack(spacing: 12) {
                if !market.snapshot.coolingDown {
                    VStack(spacing: 9) {
                        editor(market, capacity: capacity)
                        if let reason = capacity?.blocked, market.budget.room > 0 {
                            Text(reason).font(.system(size: 12, weight: .medium)).foregroundStyle(palette.warn)
                                .lineLimit(1).minimumScaleFactor(0.74)
                                .frame(maxWidth: .infinity).frame(height: 34)
                                .background(palette.warn.opacity(0.09), in: Capsule())
                                .help("沿用当前止损，原持仓与新增仓位共用单笔风险额度。仅调整倍数无法增加风险额度。")
                        } else if let issue = session.issue {
                            warning(issue)
                        } else if let problem, market.budget.room > 0 {
                            warning(problem)
                        }
                        if market.budget.room == 0 {
                            unavailable(market.budget)
                        } else if capacity?.blocked == nil {
                            previewButton(direction: direction, enabled: problem == nil && !session.busy,
                                          canChangeSide: market.position == nil)
                        }
                    }
                    .modifier(PaperCardSurface(palette: palette))
                    .accessibilityElement(children: .contain)
                    .accessibilityIdentifier("order.ticket")
                } else if let issue = session.issue {
                    warning(issue)
                }
                if paper {
                    let count = market.snapshot.positions.count
                    HStack {
                        Text("持仓 (\(count))").font(.system(size: 13, weight: .semibold))
                        Spacer()
                        if count == 0 {
                            Text("暂无模拟持仓").font(.system(size: 12)).foregroundStyle(palette.textSecondary)
                        }
                    }
                    .padding(.horizontal, 2)
                    PaperPositionRows(market: market, session: session, store: store, palette: palette)
                } else {
                    managedOrders(market)
                }
            }
            .disabled(session.busy || store.paperChart.sendingLive || store.paperChart.liveReview != nil)
        }
        .scrollIndicators(.hidden)
        .id(session.chartLimitID)
    }

    private func unavailable(_ budget: Order.Budget) -> some View {
        let reason = budget.cash == 0 ? "USDT 现金余额为 0" :
            (budget.totalUsed >= budget.totalCap * budget.cash ? "全账户已达 \(budget.totalCap)× 上限" :
                "\(coin) 已达 \(budget.symbolCap)× 上限")
        return Text(reason + (budget.cash == 0 ? "，暂无可开额度" : "，暂无可加额度"))
            .font(.system(size: 12, weight: .medium)).foregroundStyle(palette.warn)
            .lineLimit(1).minimumScaleFactor(0.8)
            .frame(maxWidth: .infinity).frame(height: 34)
            .background(palette.warn.opacity(0.09), in: Capsule())
    }

    private func editor(_ market: Order.Market, capacity: Order.ScaleInCapacity?) -> some View {
        let budget = market.budget
        let available = budget.room > 0 && capacity?.blocked == nil
        let multiple = available ? Order.input(session.draft.multiple) ?? 0 : 0
        let requested = multiple * budget.cash
        let notional = capacity?.notional(for: requested) ?? requested
        let reserve = capacity.map { $0.reserveUnit * $0.quantity(for: requested) } ?? requested
        return Group {
            HStack {
                quote("买一", market.quote.bid, palette.bull)
                Spacer()
                if session.hasDraft {
                    clearDraftButton
                    Spacer()
                }
                quote("卖一", market.quote.ask, palette.bear)
            }
            HStack(spacing: 3) {
                kindButton("市价", "market")
                kindButton("限价", "limit")
            }
            .padding(3)
            .background(palette.rowHoverBg, in: Capsule())
            .accessibilityElement(children: .contain)
            .accessibilityLabel("委托类型")
            if session.draft.kind == "limit" {
                input("委托价", "输入限价", $session.draft.price, .price)
            }
            protection(market)
            rule
            if available {
                leverage(budget, multiple: multiple, capacity: capacity)
            }
            meters(budget, added: reserve)
            if available {
                rule
                HStack(alignment: .firstTextBaseline) {
                    Text(capacity == nil ? "名义金额 (USDT)" : "预计加仓 (USDT)").font(.system(size: 12)).foregroundStyle(palette.textSecondary)
                    Spacer(minLength: 4)
                    Text(notional.formatted(.number.precision(.fractionLength(2))))
                        .font(.system(size: 16, weight: .semibold)).lineLimit(1).minimumScaleFactor(0.75)
                }
                .help(paper ? "公开行情模拟成交，挂单预占额度。实际金额以预览为准。" : "已计入开仓挂单，实际金额以预览为准。")
            }
        }
    }

    @ViewBuilder
    private func protection(_ market: Order.Market) -> some View {
        if let position = market.position {
            HStack(spacing: 6) {
                Image(systemName: "lock.fill").font(.caption2)
                Text("同向加仓 · 沿用止损").fixedSize()
                Spacer(minLength: 0)
                Text("\(position.stop) USDT").fontWeight(.medium).foregroundStyle(palette.textPrimary)
                    .lineLimit(1).minimumScaleFactor(0.75)
            }
            .font(.system(size: 12)).foregroundStyle(palette.textSecondary)
            .help("加仓沿用当前止盈止损设置")
        } else {
            HStack(spacing: 8) {
                input("止损", "留空自动", $session.draft.stop, .stop)
                Button {
                    focus = nil
                    Task { await session.calculate(automaticStop: true) }
                } label: {
                    Text("自动 ≥2%").font(.system(size: 12, weight: .medium))
                        .foregroundStyle(palette.textPrimary)
                        .frame(width: 82, height: 31)
                        .background(palette.accentSoft, in: Capsule())
                        .overlay(Capsule().strokeBorder(palette.accent.opacity(0.5)))
                        .contentShape(Capsule())
                }
                .buttonStyle(.plain).disabled(market.budget.room == 0)
                .help("留空预览时自动计算。取 1R 与入场价 2% 中较远的止损，超过 5% 风险时缩小仓位。手填或拖动可自定。")
            }
            Button {
                focus = nil
                showTargets.toggle()
            } label: {
                HStack(spacing: 6) {
                    Text("止盈")
                    Spacer()
                    Text(session.draft.targets.allSatisfy(\.isEmpty) ? "自动 3R / 5R" : "已自定义")
                    Image(systemName: showTargets ? "chevron.up" : "chevron.down").font(.caption)
                }
                .font(.system(size: 12)).foregroundStyle(palette.textSecondary)
                .frame(height: 18).contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            if showTargets {
                input("第一档", "自动 3R", $session.draft.targets[0], .first)
                input("第二档", "自动 5R", $session.draft.targets[1], .second)
            }
        }
    }

    private func leverage(_ budget: Order.Budget, multiple: Decimal, capacity: Order.ScaleInCapacity?) -> some View {
        let maxSize = NSDecimalNumber(decimal: budget.maximum).doubleValue
        return VStack(spacing: 6) {
            HStack(spacing: 6) {
                Text("余额杠杆").fontWeight(.medium).fixedSize()
                Text(capacity.map { "预计可加 " + Order.format($0.maximumNotional, digits: 2, rounding: .down) + " U" }
                     ?? ("杠杆余量 " + Order.format(budget.maximum, digits: 4, rounding: .down) + "×"))
                    .font(.caption).foregroundStyle(palette.textSecondary)
                    .lineLimit(1).minimumScaleFactor(0.8)
                Spacer(minLength: 0)
                HStack(spacing: 3) {
                    TextField("倍数", text: $session.draft.multiple)
                        .focused($focus, equals: .multiple)
                        .multilineTextAlignment(.trailing).textFieldStyle(.plain)
                        .font(.system(size: 15, weight: .semibold))
                        .accessibilityLabel("本次余额杠杆")
                    Text("×").foregroundStyle(palette.textSecondary)
                }
                .frame(width: 86, height: 27).padding(.horizontal, 8)
                .background(palette.controlTrackBg, in: RoundedRectangle(cornerRadius: 6))
                .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(focus == .multiple ? palette.accent : palette.hairline))
            }
            HStack(spacing: 6) {
                ForEach([1, 2, 3, 5], id: \.self) { value in
                    preset("\(value)×", value: Decimal(value), active: multiple == Decimal(value))
                        .disabled(Decimal(value) > budget.maximum)
                }
                preset("最大", value: budget.maximum, active: multiple == budget.maximum && ![1, 2, 3, 5].contains(multiple))
            }
            Slider(value: Binding(get: {
                min(maxSize, NSDecimalNumber(decimal: multiple).doubleValue)
            }, set: { value in
                focus = nil
                session.draft.multiple = value >= maxSize ? Order.format(budget.maximum, digits: 6, rounding: .down)
                    : Order.format(Decimal(value), digits: 2, rounding: .down)
            }), in: 0...max(maxSize, 0.000001))
            .controlSize(.small).tint(palette.accent)
            .accessibilityLabel("新增仓位倍数")
        }
    }

    private func preset(_ label: String, value: Decimal, active: Bool) -> some View {
        Button {
            focus = nil
            session.draft.multiple = Order.format(value, digits: 6, rounding: .down)
        } label: {
            Text(label).font(.system(size: 12, weight: .medium)).frame(maxWidth: .infinity).frame(height: 24)
                .background(active ? palette.accentSoft : palette.controlTrackBg, in: Capsule())
                .overlay(Capsule().strokeBorder(active ? palette.accent : palette.hairline))
                .contentShape(Rectangle())
        }.buttonStyle(.plain)
    }

    private func quote(_ label: String, _ value: String, _ color: Color) -> some View {
        Button {
            session.draft.kind = "limit"
            session.draft.price = value
            focus = .price
        } label: {
            HStack(spacing: 6) {
                Text(label).foregroundStyle(palette.textSecondary)
                Text(value).fontWeight(.semibold).foregroundStyle(color)
            }
        }.buttonStyle(.plain).help("以\(label)填入限价")
    }

    private var clearDraftButton: some View {
        Button("清除草稿") {
            focus = nil
            showTargets = false
            session.clearDraft()
        }
        .font(.system(size: 11, weight: .medium))
        .foregroundStyle(palette.textSecondary)
        .buttonStyle(.plain)
        .disabled(session.busy)
        .help("只清除未提交的下单信息，保留挂单和持仓")
    }

    private func previewButton(direction: String, enabled: Bool, canChangeSide: Bool) -> some View {
        let foreground = enabled ? ink : tint
        return HStack(spacing: 0) {
            Button {
                focus = nil
                Task { await session.calculate() }
            } label: {
                Text(session.busy ? "正在核算…" : "预览\(environmentLabel)\(direction)")
                    .font(.system(size: 14, weight: .semibold))
                    .foregroundStyle(foreground)
                    .padding(.leading, canChangeSide ? 43 : 0)
                    .frame(maxWidth: .infinity).frame(height: 36).contentShape(Rectangle())
            }
            .buttonStyle(.plain).disabled(!enabled)
            if canChangeSide {
                Rectangle().fill(foreground.opacity(0.35)).frame(width: 1, height: 18)
                Menu {
                    directionItem("做多", side: "long")
                    directionItem("做空", side: "short")
                } label: {
                    Image(systemName: "chevron.down").font(.system(size: 12, weight: .bold))
                        .foregroundStyle(foreground)
                        .frame(width: 42, height: 36).contentShape(Rectangle())
                }
                .menuStyle(.borderlessButton).menuIndicator(.hidden).frame(width: 42, height: 36)
                .accessibilityLabel("切换做多或做空").help("切换做多或做空")
            }
        }
        .background(enabled ? tint : tint.opacity(0.14), in: Capsule())
        .clipShape(Capsule())
    }

    private func directionItem(_ title: String, side: String) -> some View {
        Button {
            focus = nil
            session.changeSide(side)
        } label: {
            if session.draft.side == side { Label(title, systemImage: "checkmark") }
            else { Text(title) }
        }
    }

    private func kindButton(_ title: String, _ value: String) -> some View {
        let selected = session.draft.kind == value
        return Button {
            focus = nil
            session.draft.kind = value
            session.marketHandlesRequested = value == "market"
            if value == "limit", session.draft.price.isEmpty, let quote = session.market?.quote {
                session.draft.price = long ? quote.bid : quote.ask
            }
        } label: {
            Text(title).font(.system(size: 12, weight: selected ? .semibold : .medium))
                .foregroundStyle(selected ? palette.textPrimary : palette.textSecondary)
                .frame(maxWidth: .infinity).frame(height: 23)
                .background(selected ? palette.controlTrackBg : .clear, in: Capsule())
                .overlay(Capsule().strokeBorder(selected ? palette.hairline : .clear))
                .contentShape(Capsule())
        }.buttonStyle(.plain).accessibilityAddTraits(selected ? .isSelected : [])
    }

    private func input(_ title: String, _ hint: String, _ text: Binding<String>, _ field: Field) -> some View {
        HStack(spacing: 6) {
            Text(title).foregroundStyle(palette.textSecondary)
            TextField(hint, text: text).textFieldStyle(.plain).multilineTextAlignment(.trailing)
                .focused($focus, equals: field).accessibilityLabel(title)
                .onSubmit { focus = field == .price ? .stop : field == .first ? .second : .multiple }
            Text("USDT").font(.caption).foregroundStyle(palette.textSecondary)
        }
        .padding(.horizontal, 10).frame(height: 31)
        .background(palette.controlTrackBg, in: RoundedRectangle(cornerRadius: 6))
        .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(focus == field ? palette.accent : palette.hairline))
    }

    private func validation(_ market: Order.Market) -> String? {
        do {
            let automatic = session.calculatedStop || session.draft.needsStopSuggestion(market)
            _ = try session.draft.ticket(market, automaticStop: automatic)
            if let capacity = Order.ScaleInCapacity(market, draft: session.draft),
               let multiple = Order.input(session.draft.multiple),
               multiple * market.budget.cash < capacity.minimumReserve {
                return "本次金额不足，最少需 " + Order.format(capacity.minimumReserve, digits: 2, rounding: .up) + " U"
            }
            return nil
        }
        catch { return error.localizedDescription }
    }

    private func meters(_ budget: Order.Budget, added: Decimal) -> some View {
        VStack(spacing: 6) {
            if budget.cash > 0 {
                meter(coin, budget.symbolUsed / budget.cash, added / budget.cash, budget.symbolCap, palette.accent)
                meter("全账户", budget.totalUsed / budget.cash, added / budget.cash, budget.totalCap, palette.accent)
            } else {
                metric("\(coin) 上限", "\(budget.symbolCap)×")
                metric("全账户上限", "\(budget.totalCap)×")
            }
        }.help("持仓与开仓挂单名义金额合计 ÷ USDT 现金余额")
    }

    private func meter(_ name: String, _ used: Decimal, _ added: Decimal, _ cap: Decimal, _ color: Color) -> some View {
        let after = used + added
        let over = after > cap
        return HStack(spacing: 7) {
            Text(name).foregroundStyle(palette.textSecondary)
                .frame(width: 55, alignment: .leading)
            GeometryReader { geo in
                let factor = geo.size.width / CGFloat(truncating: NSDecimalNumber(decimal: cap))
                ZStack(alignment: .leading) {
                    Capsule().fill(palette.controlTrackBg)
                    Capsule().fill(over ? palette.bear : color.opacity(0.55))
                        .frame(width: factor * CGFloat(truncating: NSDecimalNumber(decimal: min(after, cap))))
                    Capsule().fill(used > cap ? palette.bear : color)
                        .frame(width: factor * CGFloat(truncating: NSDecimalNumber(decimal: min(used, cap))))
                }
            }
            .frame(height: 4)
            HStack(spacing: 4) {
                if added > 0 {
                    Text(Order.format(used))
                    Image(systemName: "arrow.right").font(.caption2).foregroundStyle(palette.textMuted)
                }
                Text(Order.format(after)).fontWeight(.semibold).foregroundStyle(over ? palette.bear : palette.textPrimary)
                Text("/ \(cap.description)×").foregroundStyle(palette.textSecondary)
            }
            .frame(width: 146, alignment: .trailing)
        }
        .font(.system(size: 12)).lineLimit(1).minimumScaleFactor(0.72)
    }

    private func metric(_ label: String, _ value: String) -> some View {
        HStack {
            Text(label).foregroundStyle(palette.textSecondary)
            Spacer()
            Text(value).fontWeight(.medium).lineLimit(1).minimumScaleFactor(0.8).textSelection(.enabled)
        }
    }

    private func warning(_ message: String) -> some View {
        Text(message).font(.system(size: 12)).foregroundStyle(palette.warn)
            .fixedSize(horizontal: false, vertical: true).frame(maxWidth: .infinity, alignment: .leading)
    }

    private func action(_ title: String, enabled: Bool = true, perform: @escaping () -> Void) -> some View {
        Button(action: perform) {
            Text(title).font(.system(size: 14, weight: .semibold))
                .frame(maxWidth: .infinity).frame(height: 36)
                .foregroundStyle(enabled ? ink : tint)
                .background(enabled ? tint : tint.opacity(0.14), in: Capsule())
                .contentShape(Capsule())
        }.buttonStyle(.plain).disabled(!enabled)
    }

    private func outcomeRow(_ label: String, _ price: String, _ leg: ProtectionEstimate.Leg?) -> some View {
        HStack(spacing: 7) {
            Text(label).foregroundStyle(palette.textSecondary).frame(width: 31, alignment: .leading)
            Text(price).fontWeight(.medium).textSelection(.enabled)
            Spacer(minLength: 2)
            if let leg {
                outcomeAmount(leg.amount)
                if showDetails, let ratio = leg.ratio {
                    Text(ProtectionEstimate.ratioText(ratio)).foregroundStyle(palette.textSecondary)
                }
            }
        }
        .lineLimit(1).minimumScaleFactor(0.76)
    }

    private func outcomeAmount(_ amount: Decimal) -> some View {
        Text(ProtectionEstimate.amountText(amount))
            .fontWeight(.semibold)
            .foregroundStyle(amount > 0 ? palette.bull : amount < 0 ? palette.bear : palette.textSecondary)
    }

    @ViewBuilder private func protectionOutcomes(_ plan: Order.Plan) -> some View {
        if let estimate = session.chartEstimate, let prices = plan.takeProfitPrices {
            VStack(spacing: 10) {
                Text(plan.addTo == nil ? "预计净盈亏" : "加仓后整仓净盈亏")
                    .font(.system(size: 12)).foregroundStyle(palette.textSecondary)
                    .frame(maxWidth: .infinity, alignment: .leading)
                outcomeRow("SL", plan.stop, estimate.stop)
                ForEach(prices.indices, id: \.self) { index in
                    outcomeRow("TP\(index + 1)", prices[index], estimate.targets[index])
                }
                if let total = estimate.total {
                    HStack(spacing: 6) {
                        Text("止盈合计").foregroundStyle(palette.textSecondary)
                        outcomeAmount(total)
                        Spacer(minLength: 4)
                        Text("盈亏比").foregroundStyle(palette.textSecondary)
                        Text(ProtectionEstimate.ratioText(estimate.ratio)).fontWeight(.semibold)
                    }
                    .lineLimit(1).minimumScaleFactor(0.76)
                }
            }
            .help("每档金额按分批平仓估算，档位盈亏比按同等仓位计算。综合盈亏比为止盈合计除以预计止损亏损。")
        } else {
            metric("止损价", plan.stop)
            if let prices = plan.takeProfitPrices { metric("止盈价", prices.joined(separator: "  /  ")) }

        }
    }

    private func confirmation(_ review: Order.Review) -> some View {
        let plan = review.preview.plan
        let operation = plan.addTo == nil ? side : (long ? "加多" : "加空")
        let amount = review.notional.formatted(.number.precision(.fractionLength(2)))
        let multiple = review.notional / review.budget.cash
        let actual = Order.format(multiple, digits: multiple < 0.01 ? 6 : 3, rounding: .down)
        let marketOrder = review.ticket.kind == "market"
        return Group {
            ScrollView {
                VStack(spacing: 13) {
                    HStack(alignment: .firstTextBaseline, spacing: 6) {
                        Text((marketOrder ? "市价" : "限价") + operation)
                            .font(.system(size: 15, weight: .semibold)).foregroundStyle(tint)
                        Spacer(minLength: 2)
                        Text(amount + " U").font(.system(size: 19, weight: .bold))
                        Text(actual + "×").fontWeight(.medium).foregroundStyle(palette.textSecondary)
                            .help("本次核定的余额杠杆")
                    }
                    .lineLimit(1).minimumScaleFactor(0.72)
                    if let requested = Order.number(review.ticket.balanceMultiple),
                       requested - multiple >= 0.001 || plan.riskLimited == true {
                        let reason: String = if plan.riskLimited == true { "按止损风险缩量" }
                            else if plan.addTo != nil { "按剩余风险与额度调整" }
                            else if review.reserved > review.notional { "按较高价格预占额度" }
                            else { "按可用额度和步长调整" }
                        warning(reason + "  " + Order.format(requested, digits: 4) + "× → " + actual + "×")
                    }
                    metric(marketOrder ? "预计成交价" : "委托价", plan.entry)
                    if paper, !marketOrder, let ttl = session.market?.snapshot.pendingTtlSeconds {
                        metric("挂单有效期", ttl % 60 == 0 ? "\(ttl / 60) 分钟" : "\(ttl) 秒")
                    }
                    rule
                    protectionOutcomes(plan)
                    rule
                    Button {
                        showDetails.toggle()
                    } label: {
                        HStack {
                            Text("详情")
                            Spacer()
                            Image(systemName: showDetails ? "chevron.up" : "chevron.down").font(.caption)
                        }.contentShape(Rectangle()).foregroundStyle(palette.textSecondary)
                    }.buttonStyle(.plain)
                    if showDetails {
                        metric("本次计划风险", "\(Order.format(review.risk, digits: 4)) U")
                        metric("保证金", "\(Order.format(review.margin, digits: 4)) U")
                        metric(paper ? "模拟保证金杠杆 · 全仓" : "交易所杠杆 · 全仓", "\(Order.format(Decimal(plan.leverage)))×")
                        if review.reserved > review.notional {
                            metric("额度占用", "\(Order.format(review.reserved, digits: 2)) U")
                        }
                        meters(review.budget, added: review.reserved)
                        Text("预计净盈亏含手续费和滑点，未计资金费。")
                            .font(.caption).foregroundStyle(palette.textSecondary)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
                .modifier(PaperCardSurface(palette: palette))
            }
            if let issue = session.issue { warning(issue) }
            TimelineView(.periodic(from: .now, by: 1)) { context in
                let remaining = max(0, Int(ceil(review.expires.timeIntervalSince(context.date))))
                // A scrolling preview can occupy the same screen coordinates as confirm.
                VStack(spacing: 8) {
                    if remaining > 0 {
                        action("确认\(environmentLabel)\(operation) · \(remaining)s") {
                            if let event = NSApp.currentEvent, event.type == .leftMouseUp, event.clickCount > 1 { return }
                            guard store.orderSession === session, store.activeTab.id == session.tabID,
                                  store.activeTab.symbol == session.symbol, store.orderContext != nil else { return }
                            Task { await session.confirm(review) }
                        }
                    } else {
                        action("已过期 · 重新预览") {
                            session.edit()
                            Task { await session.refresh(); await session.calculate() }
                        }
                    }
                    Button("返回修改") { session.edit() }.buttonStyle(.plain)
                        .foregroundStyle(palette.textSecondary).frame(height: 30)
                }
            }
        }
    }

    // Stitch de02576646644e638e8ffaf6087f12ae. Only show Spike-managed orders.
    @ViewBuilder private func managedOrders(_ market: Order.Market) -> some View {
        let state = market.snapshot
        let pending = state.pending ?? []
        if !state.positions.isEmpty || !pending.isEmpty {
            HStack {
                Text("Spike 托管").fontWeight(.semibold)
                Spacer()
                let editable = store.paperChart.liveWritable && store.paperChart.context == store.paperChartContext &&
                    (store.paperChart.canAmend || store.paperChart.position != nil)
                Text(editable ? "图表拖动 · 确认后生效" : "当前图表只读").font(.caption).foregroundStyle(palette.textSecondary)
            }
            ForEach(state.positions, id: \.id) { row in
                VStack(spacing: 9) {
                    HStack {
                        PaperContractLink(symbol: row.symbol, side: row.side, session: session, store: store, palette: palette)
                        Spacer(minLength: 3)
                        let checked = state.hasVerifiedProtection(row)
                        Text(checked ? "保护已核实" : "保护待核实")
                            .font(.caption).foregroundStyle(checked ? palette.bull : palette.warn)
                    }
                    if let entry = row.entry {
                        metric("开仓均价", entry)
                        if let units = Order.number(row.remaining), let quote = state.quotes[row.symbol],
                           (0...15).contains(state.serverTime - quote.time), let price = Order.number(quote.last) {
                            metric("持仓金额", "\(Order.format(units * price, digits: 2)) U")
                        }
                    }
                    metric("止损", row.stop)
                    if let prices = row.takeProfitPrices, !prices.isEmpty {
                        metric("止盈", prices.map { $0 ?? "—" }.joined(separator: "  /  "))
                    }
                }
                .modifier(PaperCardSurface(palette: palette))
            }
            ForEach(pending, id: \.id) { row in
                VStack(spacing: 9) {
                    HStack {
                        PaperContractLink(symbol: row.symbol, side: row.side, session: session, store: store, palette: palette)
                        Spacer()
                        Text(row.price.isEmpty ? "委托核对中" : "LMT \(row.price)").foregroundStyle(palette.warn)
                    }
                    if let stop = row.stop { metric("SL", stop) }
                    if let targets = row.takeProfitPrices, !targets.isEmpty {
                        metric("TP", targets.joined(separator: "  /  "))
                    }
                    if row.revision == nil { Text("只读 · 请在 OKX 核对").font(.caption).foregroundStyle(palette.textSecondary) }
                }
                .modifier(PaperCardSurface(palette: palette))
            }
        }
    }

    private func progress(_ intent: DesktopOrderJournal.Intent) -> some View {
        let result = session.receipt
        let unverified = result?.needsProtectionCheck == true
        return VStack(spacing: 12) {
            Spacer()
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    if unverified {
                        Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(palette.warn)
                    } else if result?.resolved == true {
                        Image(systemName: "info.circle").foregroundStyle(palette.textSecondary)
                    } else { ProgressView().controlSize(.small) }
                    Text("\(environmentLabel) · \(result?.title ?? "正在核对委托")").font(.headline)
                }
                HStack {
                    PaperContractLabel(symbol: intent.symbol, side: intent.side, palette: palette)
                    Spacer()
                    if unverified {
                        Text(result?.protection == "emergency-submitted" ? "减仓待确认" : "保护待核实")
                            .foregroundStyle(palette.warn).fontWeight(.semibold)
                    } else if result?.protection == "exchange-verified" {
                        Text("保护已核实").foregroundStyle(palette.bull)
                    }
                }
                if let amount = Order.number(result?.filledNotional) {
                    metric("已成交金额", "\(Order.format(amount, digits: 2)) U")
                }
                if let message = result?.message, !message.isEmpty, message != result?.title {
                    warning(message)
                } else if unverified {
                    warning("请立即到 OKX 核对持仓和止损，系统将继续核对原订单。")
                }
                if let issue = session.connectionIssue { warning(issue) }
                Text("请求编号  \(intent.id)").font(.caption).foregroundStyle(palette.textSecondary)
                    .lineLimit(1).minimumScaleFactor(0.75).textSelection(.enabled)
            }
            .modifier(PaperCardSurface(palette: palette))
            Spacer()
            if result?.resolved == true {
                let next = paper ? PaperBookSection.after(result?.status) : .entry
                Button(next == .positions ? "查看持仓" : next == .orders ? "查看挂单" : "返回下单") {
                    session.selectedSection = next
                    session.startNext()
                }
            } else {
                Button("重新核对") { session.refreshID = UUID() }.buttonStyle(.bordered)
                Text("关闭后再打开会继续核对，不会重复下单。").font(.caption).foregroundStyle(palette.textSecondary)
            }
        }
    }
}

import SwiftUI

/// Native adaptation of Stitch order panel 76c88003395d4f7cb9b4ad2968470180 and paper switcher 2866a3b378084dd1943cad11699d14fa.
struct DesktopOrderPanel: View {
    typealias Order = DesktopOrder
    @Bindable var session: DesktopOrderSession
    let store: WorkspaceStore
    let palette: TerminalPalette
    @State private var showTargets = false
    @State private var showPaperBook = false
    @State private var pendingAction: Order.PaperAction?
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
                ScrollView {
                    editor(market)
                        .disabled(session.busy)
                }
                .scrollIndicators(.hidden)
                if let issue = session.issue ?? validation(market) {
                    if session.issue == nil && issue == "请输入有效的止损价" {
                        Text("填写止损价，或点「自动 1R」按风险预算计算。")
                            .foregroundStyle(palette.textSecondary).font(.caption)
                    } else { warning(issue) }
                }
                action(session.busy ? "正在核算…" : "预览\(environmentLabel)\(market.position == nil ? side : (long ? "加多" : "加空"))") {
                    focus = nil
                    pendingAction = nil
                    Task { await session.calculate() }
                }
                .disabled(session.busy || validation(market) != nil)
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
        .onChange(of: session.market?.snapshot.pending) { _, orders in
            if case let .cancel(row) = pendingAction, orders?.contains(row) != true { pendingAction = nil }
        }
        .onChange(of: session.market?.snapshot.positions) { _, positions in
            if case let .close(row) = pendingAction, positions?.contains(row) != true { pendingAction = nil }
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
        .onChange(of: session.account) { _, account in
            if let account, !account.isPaper { lastLiveID = account.id }
        }
        .task(id: session.refreshID) { await session.follow() }
    }

    private var header: some View {
        VStack(spacing: 10) {
            HStack(spacing: 7) {
                CoinAvatarView(symbol: session.symbol, size: 22)
                Text("\(coin) / USDT 永续").font(.system(size: 16, weight: .semibold)).lineLimit(1).minimumScaleFactor(0.8)
                Text("OKX").font(.caption).foregroundStyle(palette.textSecondary)
                Spacer()
                Button { store.orderSession = nil } label: {
                    Image(systemName: "xmark").frame(width: 24, height: 24).contentShape(Rectangle())
                }
                .buttonStyle(.plain).help("关闭下单面板")
            }
            HStack(spacing: 8) {
                if let account = session.account {
                    HStack(spacing: 2) {
                        environmentButton("模拟", selected: paper, color: palette.accent, account: .paper)
                        environmentButton(fixture ? "测试" : "实盘", selected: !paper, color: palette.warn,
                                          account: liveAccounts.first { $0.id == lastLiveID } ?? liveAccounts.first)
                    }
                    .padding(3).background(palette.gutterBg, in: RoundedRectangle(cornerRadius: 7))
                    .overlay(RoundedRectangle(cornerRadius: 7).strokeBorder(palette.hairline))
                    .disabled(session.intent != nil || session.busy)
                    if !paper {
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
                    }
                }
                Spacer(minLength: 0)
                if let cash = session.review?.budget.cash ?? session.market?.budget.cash {
                    Text("余额 \(cash.formatted(.number.precision(.fractionLength(0...2)))) U")
                        .lineLimit(1).minimumScaleFactor(0.75).layoutPriority(1)
                        .foregroundStyle(palette.textSecondary).font(.system(size: 12))
                        .help("USDT 现金余额，不含未实现盈亏")
                }
            }
        }
    }

    private func select(_ account: Order.Account) {
        guard account != session.account, !session.busy, session.intent == nil else { return }
        focus = nil
        showTargets = false
        showPaperBook = false
        pendingAction = nil
        session.select(account)
        store.orderAccountID = session.account?.id
    }

    private func environmentButton(_ name: String, selected: Bool, color: Color, account: Order.Account?) -> some View {
        Button {
            if let account { select(account) }
        } label: {
            Text(name).font(.system(size: 12, weight: selected ? .semibold : .medium))
                .foregroundStyle(selected ? color : palette.textSecondary)
                .frame(width: 48, height: 24)
                .background(selected ? color.opacity(0.15) : .clear, in: RoundedRectangle(cornerRadius: 5))
                .overlay(RoundedRectangle(cornerRadius: 5).strokeBorder(selected ? color.opacity(0.5) : .clear))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(selected ? .isSelected : [])
        .help(account == nil ? "本机实盘服务不可用，重新打开面板后再试" : "切换到\(name)账户")
        .disabled(account == nil)
    }

    private func paperBook(_ state: Order.Snapshot) -> some View {
        let orders = state.pending ?? []
        return VStack(spacing: 8) {
            Button {
                showPaperBook.toggle()
                pendingAction = nil
            } label: {
                HStack(spacing: 6) {
                    Image(systemName: showPaperBook ? "chevron.down" : "chevron.right").font(.caption)
                    Text("模拟持仓 \(state.positions.count) · 挂单 \(orders.count)")
                    Spacer()
                    if let equity = state.equity, let value = Decimal(string: equity) {
                        Text("权益 \(value.formatted(.number.precision(.fractionLength(0...2)))) U")
                            .foregroundStyle(palette.textSecondary)
                    }
                }
                .font(.system(size: 12, weight: .medium))
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            if showPaperBook {
                if orders.isEmpty && state.positions.isEmpty {
                    Text("暂无模拟持仓和挂单").font(.caption).foregroundStyle(palette.textSecondary)
                }
                ForEach(state.positions, id: \.id) { row in
                    paperRow(.close(row), symbol: row.symbol, side: row.side,
                             detail: "\(row.remaining ?? "—") \(PriceFormatter.shortSymbol(row.symbol)) · 均价 \(row.entry ?? "—")")
                }
                ForEach(orders, id: \.id) { row in
                    paperRow(.cancel(row), symbol: row.symbol, side: row.side, detail: "限价 \(row.price)")
                }
            }
        }
        .padding(10)
        .background(palette.gutterBg, in: RoundedRectangle(cornerRadius: 7))
    }

    private func paperRow(_ action: Order.PaperAction, symbol: String, side: String, detail: String) -> some View {
        HStack(spacing: 6) {
            VStack(alignment: .leading, spacing: 3) {
                Text("\(PriceFormatter.shortSymbol(symbol)) · \(side == "long" ? "多" : "空")")
                    .fontWeight(.semibold).foregroundStyle(side == "long" ? palette.bull : palette.bear)
                Text(detail).foregroundStyle(palette.textSecondary).lineLimit(1).minimumScaleFactor(0.7)
            }
            Spacer(minLength: 2)
            if pendingAction == action {
                Button("取消") { pendingAction = nil }
                Button("确认\(action.title)") {
                    pendingAction = nil
                    Task { await session.managePaper(action) }
                }
            } else {
                Button(action.title) { pendingAction = action }
            }
        }
        .font(.system(size: 12))
        .controlSize(.small)
    }

    private func editor(_ market: Order.Market) -> some View {
        let budget = market.budget
        let multiple = Order.input(session.draft.multiple) ?? 0
        let notional = multiple * budget.cash
        return VStack(spacing: 12) {
            HStack {
                quote("买一", market.quote.bid, palette.bull)
                Spacer()
                quote("卖一", market.quote.ask, palette.bear)
            }
            HStack(spacing: 3) {
                sideButton("做多", "long")
                sideButton("做空", "short")
            }
            .padding(3).background(palette.rowHoverBg, in: RoundedRectangle(cornerRadius: 8))
            .disabled(market.position != nil)
            Picker("委托类型", selection: $session.draft.kind) {
                Text("市价").tag("market")
                Text("限价").tag("limit")
            }
            .labelsHidden().pickerStyle(.segmented)
            .onChange(of: session.draft.kind) { _, kind in
                if kind == "limit", session.draft.price.isEmpty {
                    session.draft.price = long ? market.quote.bid : market.quote.ask
                }
            }
            if session.draft.kind == "limit" {
                input("委托价", "输入限价", $session.draft.price, .price)
            }
            HStack {
                input(market.position == nil ? "止损" : "沿用止损", "输入价格", $session.draft.stop, .stop)
                    .disabled(market.position != nil)
                if market.position == nil {
                    Button("自动 1R") {
                        focus = nil
                        Task { await session.calculate(automaticStop: true) }
                    }
                    .disabled(budget.room == 0)
                    .help("按本单仓位与原 5% 风险预算计算一次止损，预览时再次核算")
                }
            }
            if market.position == nil {
                DisclosureGroup(isExpanded: $showTargets) {
                    VStack(spacing: 8) {
                        input("第一档", "自动 3R", $session.draft.targets[0], .first)
                        input("第二档", "自动 5R", $session.draft.targets[1], .second)
                    }.padding(.top, 6)
                } label: {
                    Text(session.draft.targets.allSatisfy(\.isEmpty) ? "止盈 · 自动 3R / 5R" : "止盈 · 已自定义")
                        .font(.system(size: 12)).foregroundStyle(palette.textSecondary)
                }
            } else {
                Text("同向加仓，沿用当前保护设置").foregroundStyle(palette.textSecondary)
            }
            rule
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text("本次余额杠杆").fontWeight(.medium)
                    Text("还可加 " + Order.format(budget.maximum, digits: 4, rounding: .down) + "×")
                        .font(.caption).foregroundStyle(palette.textSecondary)
                }
                Spacer()
                TextField("倍数", text: $session.draft.multiple)
                    .focused($focus, equals: .multiple)
                    .multilineTextAlignment(.trailing).textFieldStyle(.plain)
                    .font(.system(size: 19, weight: .semibold, design: .rounded))
                    .frame(width: 97).padding(5)
                    .background(palette.gutterBg, in: RoundedRectangle(cornerRadius: 6))
                    .accessibilityLabel("本次余额杠杆")
                Text("×").font(.headline)
            }
            VStack(spacing: 5) {
                HStack(spacing: 6) {
                    ForEach([1, 2, 3, 5], id: \.self) { value in
                        preset("\(value)×", value: Decimal(value), active: multiple == Decimal(value))
                            .disabled(Decimal(value) > budget.maximum)
                    }
                    preset("最大", value: budget.maximum, active: multiple == budget.maximum)
                        .disabled(budget.room == 0)
                }
                let maxSize = NSDecimalNumber(decimal: budget.maximum).doubleValue
                Slider(value: Binding(get: {
                    min(maxSize, NSDecimalNumber(decimal: multiple).doubleValue)
                }, set: { value in
                    focus = nil
                    session.draft.multiple = value >= maxSize ? Order.format(budget.maximum, digits: 6, rounding: .down)
                        : Order.format(Decimal(value), digits: 2, rounding: .down)
                }), in: 0...max(maxSize, 0.000001))
                .controlSize(.small).disabled(maxSize == 0)
                .accessibilityLabel("新增仓位倍数")
            }
            meters(budget, added: notional)
            rule
            metric("目标名义金额", "\(Order.format(notional, digits: 2)) USDT")
            metric("预估数量", session.draft.estimatedQuantity(market).map { "≈ \(Order.format($0, digits: 8, rounding: .down)) \(coin)" } ?? "—")
            if paper { paperBook(market.snapshot) }
            Text(paper ? "使用公开行情模拟成交，挂单会预占额度。" : "已计入开仓挂单，实际数量以预览核算为准。")
                .font(.caption).foregroundStyle(palette.textSecondary).frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private func preset(_ label: String, value: Decimal, active: Bool) -> some View {
        Button {
            focus = nil
            session.draft.multiple = Order.format(value, digits: 6, rounding: .down)
        } label: {
            Text(label).fontWeight(.medium).frame(maxWidth: .infinity).frame(height: 26)
                .background(active ? palette.accentSoft : palette.rowHoverBg, in: RoundedRectangle(cornerRadius: 5))
                .overlay(RoundedRectangle(cornerRadius: 5).strokeBorder(active ? palette.accent : palette.hairline))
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

    private func sideButton(_ title: String, _ value: String) -> some View {
        let selected = session.draft.side == value
        return Button {
            if !selected {
                session.draft.side = value
                session.draft.stop = ""
                session.draft.targets = ["", ""]
            }
        } label: {
            Text(title).fontWeight(.semibold).frame(maxWidth: .infinity).frame(height: 29)
                .foregroundStyle(selected ? ink : palette.textSecondary)
                .background(selected ? tint : .clear, in: RoundedRectangle(cornerRadius: 6))
                .contentShape(Rectangle())
        }.buttonStyle(.plain)
    }

    private func input(_ title: String, _ hint: String, _ text: Binding<String>, _ field: Field) -> some View {
        HStack(spacing: 6) {
            Text(title).foregroundStyle(palette.textSecondary)
            TextField(hint, text: text).textFieldStyle(.plain).multilineTextAlignment(.trailing)
                .focused($focus, equals: field).accessibilityLabel(title)
                .onSubmit { focus = field == .price ? .stop : field == .first ? .second : .multiple }
            Text("USDT").font(.caption).foregroundStyle(palette.textSecondary)
        }
        .padding(.horizontal, 10).frame(height: 34)
        .background(palette.gutterBg, in: RoundedRectangle(cornerRadius: 6))
        .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(focus == field ? palette.accent : palette.hairline))
    }

    private func validation(_ market: Order.Market) -> String? {
        do { _ = try session.draft.ticket(market); return nil }
        catch { return error.localizedDescription }
    }

    private func meters(_ budget: Order.Budget, added: Decimal) -> some View {
        VStack(spacing: 10) {
            if budget.cash > 0 {
                meter(coin, budget.symbolUsed / budget.cash, added / budget.cash, budget.symbolCap, palette.accent)
                meter("全账户", budget.totalUsed / budget.cash, added / budget.cash, budget.totalCap, .purple)
            } else {
                metric("\(coin) 上限", "\(budget.symbolCap)×")
                metric("全账户上限", "\(budget.totalCap)×")
            }
        }.help("持仓与开仓挂单名义金额合计 ÷ USDT 现金余额")
    }

    private func meter(_ name: String, _ used: Decimal, _ added: Decimal, _ cap: Decimal, _ color: Color) -> some View {
        let after = used + added
        let over = after > cap
        return VStack(spacing: 5) {
            HStack(spacing: 5) {
                Text(name).foregroundStyle(palette.textSecondary)
                Spacer()
                Text(Order.format(used))
                Image(systemName: "arrow.right").font(.caption2).foregroundStyle(palette.textMuted)
                Text(Order.format(after)).fontWeight(.semibold).foregroundStyle(over ? palette.bear : palette.textPrimary)
                Text("/ \(cap.description)×").foregroundStyle(palette.textSecondary)
            }
            GeometryReader { geo in
                let factor = geo.size.width / CGFloat(truncating: NSDecimalNumber(decimal: cap))
                ZStack(alignment: .leading) {
                    Capsule().fill(palette.rowHoverBg)
                    Capsule().fill(over ? palette.bear : color.opacity(0.55))
                        .frame(width: factor * CGFloat(truncating: NSDecimalNumber(decimal: min(after, cap))))
                    Capsule().fill(color)
                        .frame(width: factor * CGFloat(truncating: NSDecimalNumber(decimal: min(used, cap))))
                }
            }.frame(height: 4)
        }.font(.system(size: 12))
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

    private func action(_ title: String, perform: @escaping () -> Void) -> some View {
        Button(action: perform) {
            Text(title).font(.system(size: 14, weight: .semibold))
                .frame(maxWidth: .infinity).frame(height: 38).foregroundStyle(ink)
                .background(tint, in: RoundedRectangle(cornerRadius: 8))
                .contentShape(Rectangle())
        }.buttonStyle(.plain)
    }

    private func confirmation(_ review: Order.Review) -> some View {
        let plan = review.preview.plan
        let amount = Order.format(review.notional, digits: 4)
        let actual = Order.format(review.notional / review.budget.cash, digits: 6, rounding: .down)
        return Group {
            ScrollView {
                VStack(spacing: 14) {
                    HStack {
                        Text("\(review.ticket.kind == "market" ? "市价" : "限价")\(plan.addTo == nil ? "开仓" : "加仓") · \(side)")
                            .font(.headline).foregroundStyle(tint)
                        Spacer()
                        Text("\(actual)×").font(.title2.bold())
                    }
                    if let requested = Order.number(review.ticket.balanceMultiple),
                       requested - review.notional / review.budget.cash >= 0.001 {
                        let detail = plan.riskLimited == true ? "已按止损风险缩量。" :
                            (review.reserved > review.notional ? "按较高的行情价预占额度。" : "已计入费用、可用额度和合约步长。")
                        warning("申请 \(review.ticket.balanceMultiple)×，核定 \(actual)×。\(detail)")
                    }
                    metric("名义金额", "\(amount) USDT")
                    metric("委托数量", "\(Order.number(plan.quantity)?.description ?? plan.quantity) \(coin)")
                    metric(review.ticket.kind == "market" ? "预估成交价" : "委托价", plan.entry)
                    metric("止损价", plan.stop)
                    if let prices = plan.takeProfitPrices { metric("止盈价", prices.joined(separator: "  /  ")) }
                    metric("计划风险（含成本）", "\(Order.format(review.risk, digits: 4)) U")
                    rule
                    metric("保证金", "\(Order.format(review.margin, digits: 4)) U")
                    metric(paper ? "模拟保证金杠杆 · 全仓" : "交易所杠杆 · 全仓", "\(Order.format(Decimal(plan.leverage)))×")
                    if review.reserved > review.notional {
                        metric("按较高价格占用额度", "\(Order.format(review.reserved, digits: 2)) U")
                    }
                    meters(review.budget, added: review.reserved)
                    Text(paper ? "仅使用模拟资金，按公开行情撮合，不会发送到交易所。" : "提交前会再次核算余额与挂单。实际成交可能与预览有差异。")
                        .font(.caption).foregroundStyle(palette.textSecondary)
                }
            }
            if let issue = session.issue { warning(issue) }
            TimelineView(.periodic(from: .now, by: 1)) { context in
                let remaining = max(0, Int(ceil(review.expires.timeIntervalSince(context.date))))
                // Keep submission outside the previous preview button’s hit area.
                VStack(spacing: 8) {
                    if remaining > 0 {
                        action("确认\(environmentLabel)\(side) · \(remaining)s") {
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
                    Button { session.edit() } label: {
                        Text("返回修改").frame(maxWidth: .infinity).frame(height: 32).contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }
            }
        }
    }

    private func progress(_ intent: DesktopOrderJournal.Intent) -> some View {
        let result = session.receipt
        return VStack(spacing: 15) {
            Spacer()
            if result?.resolved == true {
                Image(systemName: ["rejected", "cancelled", "interrupted"].contains(result?.status ?? "") ? "info.circle" : "checkmark.circle")
                    .font(.largeTitle)
            } else { ProgressView().controlSize(.small) }
            Text("\(environmentLabel) · \(result?.title ?? "正在核对委托")").font(.headline)
            Text("\(PriceFormatter.shortSymbol(intent.symbol)) · \(intent.side == "long" ? "做多" : "做空")")
            if let message = result?.message ?? session.connectionIssue { warning(message) }
            Text("请求编号  \(intent.id)").font(.caption).foregroundStyle(palette.textSecondary).textSelection(.enabled)
            Spacer()
            if result?.resolved == true {
                Button("返回下单") { session.startNext() }
            } else {
                Text("可关闭面板，再次打开时会继续核对。").font(.caption)
            }
        }
    }
}

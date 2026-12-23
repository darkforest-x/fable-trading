import Foundation

extension DesktopOrder {
    /// The percentage is a floor for suggested stops only. The service
    /// still sizes the final ticket from its own risk budget and costs.
    static func suggestedStop(oneR: Decimal, entry: Decimal, long: Bool, tick: Decimal) throws -> Decimal {
        guard entry > 0, tick > 0, oneR > 0, long ? oneR < entry : oneR > entry else {
            throw Failure("自动止损方向无效，请刷新报价或手动输入止损")
        }
        var units = (entry * (long ? 98 : 102) / 100) / tick
        var ticks = Decimal()
        NSDecimalRound(&ticks, &units, 0, long ? .down : .up)
        let limit = ticks * tick
        guard !limit.isNaN, limit > 0 else { throw Failure("当前合约无法设置 2% 自动止损，请手动输入") }
        return long ? min(oneR, limit) : max(oneR, limit)
    }

    static func chartLimitPrice(_ price: Double, tick: Decimal) -> String? {
        guard price.isFinite, price > 0, !tick.isNaN, tick > 0,
              let value = Decimal(string: String(price), locale: Locale(identifier: "en_US_POSIX")),
              !value.isNaN, value > 0 else { return nil }

        var units = Decimal()
        var valueCopy = value
        var tickCopy = tick
        let division = NSDecimalDivide(&units, &valueCopy, &tickCopy, .plain)
        guard division == .noError || division == .lossOfPrecision else { return nil }

        var roundedUnits = Decimal()
        NSDecimalRound(&roundedUnits, &units, 0, .plain)
        guard !roundedUnits.isNaN, roundedUnits > 0 else { return nil }

        var roundedPrice = Decimal()
        var roundedUnitsCopy = roundedUnits
        var tickCopyForProduct = tick
        let multiplication = NSDecimalMultiply(&roundedPrice, &roundedUnitsCopy, &tickCopyForProduct, .plain)
        guard multiplication == .noError || multiplication == .lossOfPrecision,
              !roundedPrice.isNaN, roundedPrice > 0 else { return nil }

        let formatted = NSDecimalNumber(decimal: roundedPrice).stringValue
        guard let parsed = number(formatted), parsed > 0 else { return nil }
        return formatted
    }

    static func number(_ string: String?) -> Decimal? {
        guard let string, !string.isEmpty, string.count <= 48,
              string.range(of: #"^(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$"#,
                           options: .regularExpression) != nil,
              let value = Decimal(string: string, locale: Locale(identifier: "en_US_POSIX")),
              !value.isNaN else { return nil }
        return value
    }

    static func input(_ string: String) -> Decimal? {
        let raw = string.trimmingCharacters(in: .whitespacesAndNewlines)
        guard raw.count <= 32, !raw.lowercased().contains("e"), let value = number(raw), value > 0 else { return nil }
        return value
    }

    static func format(_ value: Decimal, digits: Int = 3, rounding: Decimal.RoundingMode = .plain) -> String {
        var value = value, rounded = Decimal()
        NSDecimalRound(&rounded, &value, digits, rounding)
        return NSDecimalNumber(decimal: rounded).stringValue
    }

    struct Budget {
        let cash, symbolCap, totalCap, symbolUsed, totalUsed: Decimal

        init(_ limits: Limits?, symbol: String) throws {
            guard let limits else { throw Failure("本机交易服务尚未更新，暂不能在 Mac 下单") }
            guard limits.supported else { throw Failure(limits.reason ?? "本机服务暂不支持余额杠杆下单") }
            let cap: Decimal = ["BTC-USDT-SWAP", "ETH-USDT-SWAP"].contains(symbol) ? 10 : 5
            guard limits.symbol == symbol, limits.balanceBasis == "cashBal",
                  number(limits.symbolCapMultiple) == cap, number(limits.accountCapMultiple) == 37,
                  let balance = number(limits.balance),
                  let used = number(limits.symbolUsedNotional),
                  let total = number(limits.accountUsedNotional), total >= used else {
                throw Failure("余额或持仓额度无法核对，请刷新账户")
            }
            cash = balance
            symbolCap = cap
            totalCap = 37
            symbolUsed = used
            totalUsed = total
        }

        var room: Decimal { max(0, min(symbolCap * cash - symbolUsed, totalCap * cash - totalUsed)) }
        var maximum: Decimal { cash > 0 ? room / cash : 0 }
        var currentMultiple: Decimal? { cash > 0 ? totalUsed / cash : nil }

        func issue(_ multiple: Decimal) -> String? {
            guard cash > 0 else { return "交易账户 USDT 现金余额为 0，暂无可开额度" }
            let notional = multiple * cash
            if notional + totalUsed > totalCap * cash { return "全账户上限 37×，本次最多可加 \(format(maximum, digits: 6, rounding: .down))×" }
            if notional + symbolUsed > symbolCap * cash { return "本币上限 \(symbolCap)×，本次最多可加 \(format(maximum, digits: 6, rounding: .down))×" }
            return nil
        }
    }

    struct Market {
        let snapshot: Snapshot
        let budget: Budget
        let quote: Quote
        let position: Position?
        let symbol: String
        let tick: Decimal
        let receivedAt = Date()

        init(_ state: Snapshot, account: String, symbol: String) throws {
            guard state.mode == Account.mode(for: account), state.accountId == account else { throw Failure("账户或交易环境已变，请重新选择") }
            if let message = state.privateError, !message.isEmpty { throw Failure(message) }
            budget = try Budget(state.entryLimits, symbol: symbol)
            guard let instrument = state.instruments[symbol], instrument.tradable != false,
                  let step = number(instrument.tick), step > 0 else { throw Failure("当前合约不可开仓") }
            guard let q = state.quotes[symbol], let bid = number(q.bid), let ask = number(q.ask),
                  bid > 0, ask >= bid, (number(q.last) ?? 0) > 0, (0...15).contains(state.serverTime - q.time) else {
                throw Failure("等待该合约的最新买卖价")
            }
            snapshot = state
            self.symbol = symbol
            tick = step
            quote = q
            position = state.positions.first { $0.symbol == symbol }
        }

        var fresh: Bool { Date().timeIntervalSince(receivedAt) + snapshot.serverTime - quote.time <= 15 }

        // Unlock only on a fresh ledger response. A local clock change must
        // never authorize an entry that the service still considers blocked.
        func cooldownText(at date: Date) -> String {
            guard let until = snapshot.cooldownUntil, snapshot.coolingDown else { return "" }
            let left = until - snapshot.serverTime - max(0, date.timeIntervalSince(receivedAt))
            guard left > 0 else { return "正在核对" }
            let seconds = Int(min(ceil(left), 999 * 3600))
            return String(format: "%02d:%02d:%02d", seconds / 3600, seconds / 60 % 60, seconds % 60)
        }
    }

    // Mirror the paper service's reserve for the existing position. This is
    // a display estimate only. Preview still owns the accepted order size.
    struct ScaleInCapacity {
        let remainingRisk, minimumRisk, maximumNotional, minimumReserve: Decimal
        let entry, reserveUnit, maxQuantity, step: Decimal

        init?(_ market: Market, draft: Draft) {
            let state = market.snapshot
            guard state.mode == "paper", state.accountId == Account.paper.id,
                  let position = market.position, let stop = input(position.stop),
                  let risk = number(state.scaleInRemainingBudget), let fraction = number(state.policy?.riskFraction),
                  let fee = number(state.policy?.feeRate), let slip = number(state.policy?.slippageRate),
                  let spec = state.instruments[market.symbol], let step = number(spec.step), step > 0,
                  let minimum = number(spec.minimum), minimum > 0,
                  let mark = number(market.quote.last), let best = number(position.side == "long" ? market.quote.ask : market.quote.bid)
            else { return nil }
            let sign: Decimal = position.side == "long" ? 1 : -1
            let price = draft.kind == "limit" ? input(draft.price) : best * (1 + sign * slip)
            guard let price, price > 0, (price - stop) * sign > 0 else { return nil }
            let adverse = max(0, (price - mark) * sign)
            let unit = (price - stop) * sign + price * (2 * fee + slip) + (price * fee + adverse) * fraction
            let reserve = max(price, mark)
            let room = min(market.budget.room, number(state.entryLimits?.feeAdjustedRoom) ?? market.budget.room)
            var available = min(risk / unit, room / reserve)
            if let collateral = number(state.entryLimits?.collateralNotional) {
                available = min(available, collateral / price)
            }
            self.step = step
            entry = price
            reserveUnit = reserve
            remainingRisk = risk
            let least = Self.lots(minimum, step, .up)
            minimumRisk = least * unit
            minimumReserve = least * reserve
            maxQuantity = Self.lots(available, step, .down)
            maximumNotional = maxQuantity * price
        }

        private static func lots(_ quantity: Decimal, _ step: Decimal, _ mode: Decimal.RoundingMode) -> Decimal {
            var units = quantity / step
            var count = Decimal()
            NSDecimalRound(&count, &units, 0, mode)
            return count * step
        }

        func quantity(for requested: Decimal) -> Decimal {
            Self.lots(min(requested / reserveUnit, maxQuantity), step, .down)
        }

        func notional(for requested: Decimal) -> Decimal {
            quantity(for: requested) * entry
        }

        var blocked: String? {
            if remainingRisk < minimumRisk {
                let left = format(remainingRisk, digits: 4, rounding: .down)
                let required = format(minimumRisk, digits: 4, rounding: .up)
                return "剩余风险 \(left) U，最小加仓需 \(required) U"
            }
            return maxQuantity * reserveUnit < minimumReserve ? "剩余额度不足最小加仓金额" : nil
        }
    }

    struct Draft: Equatable {
        var side = "long"
        var kind = "market"
        var price = ""
        var multiple = "1"
        var stop = ""
        var targets = ["", ""]

        func needsStopSuggestion(_ market: Market) -> Bool {
            market.position == nil && stop.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        }

        /// Estimate before risk limits, lot rounding and collateral. Low limit prices
        /// reserve the higher live mark, just as they do in the service preview.
        func estimatedQuantity(_ market: Market) -> Decimal? {
            guard market.budget.cash > 0, let multiple = input(multiple), let mark = number(market.quote.last) else { return nil }
            let entry: Decimal
            if kind == "limit" {
                guard let value = input(price) else { return nil }
                entry = value
            } else {
                let isLong = (market.position?.side ?? side) == "long"
                guard let best = number(isLong ? market.quote.ask : market.quote.bid) else { return nil }
                let slippage = number(market.snapshot.policy?.slippageRate) ?? 0
                entry = best * (1 + (isLong ? slippage : -slippage))
            }
            return multiple * market.budget.cash / max(mark, entry)
        }

        func ticket(_ market: Market, automaticStop: Bool = false) throws -> Ticket {
            guard market.fresh else { throw Failure("行情已过期，等待刷新") }
            guard let size = input(multiple) else { throw Failure("请输入大于 0 的余额倍数") }
            if let issue = market.budget.issue(size) { throw Failure(issue) }
            func priceValue(_ raw: String, field: String) throws -> Decimal {
                guard let value = input(raw) else { throw Failure("请输入有效的\(field)") }
                let ticks = value / market.tick
                guard number(format(ticks, digits: 0)) == ticks else { throw Failure("\(field)的最小单位为 \(market.tick)") }
                return value
            }
            let direction = market.position?.side ?? side
            let limit = kind == "limit" ? try priceValue(price, field: "委托价") : nil
            let reference = limit ?? number(direction == "long" ? market.quote.ask : market.quote.bid)!
            var stopValue = ""
            if !automaticStop {
                let value = try priceValue(market.position?.stop ?? stop, field: "止损价")
                guard direction == "long" ? value < reference : value > reference else {
                    throw Failure(direction == "long" ? "做多止损应低于开仓价" : "做空止损应高于开仓价")
                }
                stopValue = value.description
            }
            var custom: [String?]?
            if market.position == nil, targets.contains(where: { !$0.isEmpty }) {
                custom = try targets.map { raw -> String? in
                    guard !raw.isEmpty else { return nil }
                    return try priceValue(raw, field: "止盈价").description
                }
            }
            return Ticket(symbol: market.symbol, side: direction, kind: kind, price: limit?.description ?? "",
                          stop: stopValue, balanceMultiple: size.description, takeProfits: automaticStop ? nil : custom)
        }
    }

    struct Review {
        let account: Account
        let ticket: Ticket
        let preview: Preview
        let budget: Budget
        let notional, reserved, margin, risk: Decimal
        let expires: Date
        let id = UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()

        init(account: Account, market: Market, ticket: Ticket, preview: Preview) throws {
            let budget = try Budget(preview.entryLimits, symbol: ticket.symbol)
            let plan = preview.plan
            guard budget.cash > 0, preview.mode == Account.mode(for: account.id), preview.mode == market.snapshot.mode, !preview.previewId.isEmpty,
                  account.id == market.snapshot.accountId, account.environment == preview.mode,
                  preview.policyRevision == market.snapshot.policyRevision, plan.addTo == market.position?.id,
                  number(plan.stop) == number(ticket.stop), let requested = input(ticket.balanceMultiple),
                  let notional = number(plan.notional), notional > 0, notional <= requested * budget.cash,
                  let reserved = number(plan.reservedNotional ?? plan.notional),
                  reserved >= notional, reserved <= budget.room, (number(plan.quantity) ?? 0) > 0,
                  let margin = number(plan.margin), margin > 0, let risk = number(plan.risk), risk > 0,
                  plan.leverage.isFinite, plan.leverage > 0, (number(plan.entry) ?? 0) > 0 else {
                throw Failure("预览与本次委托不一致，请刷新后重试")
            }
            self.budget = budget
            self.notional = notional
            self.reserved = reserved
            self.margin = margin
            self.risk = risk
            self.ticket = ticket
            self.account = account
            self.preview = preview
            expires = Date().addingTimeInterval(45)
        }

        var entry: Entry {
            Entry(requestId: id, previewId: preview.previewId, policyRevision: preview.policyRevision, ticket: ticket,
                  confirmedLive: account.environment == "okx_live")
        }
    }
}
